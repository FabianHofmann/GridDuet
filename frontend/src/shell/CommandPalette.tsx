import { Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { create } from "zustand";
import { isAttached, isBranch } from "../core/catalogue";
import { SECTIONS, allCommands, useCommands, type Command } from "../core/commands";
import type { ComponentType } from "../core/generated";
import { BUILT_IN, selectGroup, useGroups } from "../core/groups";
import { isPressed, keyLabel } from "../core/keys";
import { lookAt } from "../core/opened";
import { search } from "../core/search";
import { select, useStore } from "../core/store";
import { TypeDot } from "../ui/TypeDot";
import { isNetworkDrawn } from "./MainArea";
import "./palette.css";

/** More of one kind are no help. Another letter finds them sooner. */
const MOST = 30;
const KEYS = ["Mod+K", "Mod+P", "Mod+Shift+P"];

/** Each opening has its own number, because the last one may still be closing. */
const usePalette = create<{ open: number | null; count: number }>(() => ({ open: null, count: 0 }));
const openPalette = () => usePalette.setState(({ count }) => ({ open: count + 1, count: count + 1 }));
const closePalette = (mine: number) =>
  usePalette.setState(({ open }) => ({ open: open === mine ? null : open }));

interface Entry {
  key: string;
  title: string;
  icon?: ReactNode;
  /** Beside the title: the keys, or what it is. */
  hint?: ReactNode;
  /** With `add`, it joins the selection. */
  run: (add: boolean) => unknown;
}
interface Section {
  title: string;
  entries: Entry[];
}

const hasPlace = (type: ComponentType) => type === "Bus" || isBranch(type) || isAttached(type);

const asEntry = ({ title, section, keys, run }: Command): Entry => ({
  key: `${section} ${title}`,
  title,
  hint: keys && <kbd>{keyLabel(keys[0]!)}</kbd>,
  run,
});

function useSections(query: string): Section[] {
  const items = useStore((s) => s.items);
  const groups = useGroups();
  const labels = useMemo(
    () =>
      (groups?.groups ?? [])
        // Buses are among the components.
        .filter(({ name }) => name !== "bus")
        .flatMap(({ name: group, labels }) => labels.map(({ name, members }) => ({ group, name, members }))),
    [groups],
  );
  const composites = useMemo(
    () => (groups?.composite_types ?? []).flatMap(({ name: type, composites }) => composites.map(({ name }) => ({ type, name }))),
    [groups],
  );
  const possible = allCommands().filter(({ isDisabled }) => !isDisabled);
  const commands = SECTIONS.flatMap((title) => possible.filter(({ section }) => section === title));
  if (!query.trim())
    return SECTIONS.map((title) => ({
      title,
      entries: commands.filter(({ section }) => section === title).map(asEntry),
    }));

  const show = (...[ref]: Parameters<typeof lookAt>) => isNetworkDrawn() && lookAt(ref);
  const byTitle = search(query, commands, ({ title }) => title, MOST);
  // Other words come last, because the user cannot see why they fit.
  const byWords = search(
    query,
    commands.filter((command) => !byTitle.found.includes(command)),
    ({ title, section, words }) => `${section} ${title} ${words ?? ""}`,
    MOST,
  );
  const ofGroups = search(query, labels, ({ name }) => name, MOST);
  const ofComposites = search(query, composites, ({ name }) => name, MOST);
  const ofItems = search(query, items.filter(({ type }) => type !== "Carrier"), ({ name }) => name, MOST);
  const sections = [
    {
      title: "Commands",
      best: Math.max(byTitle.best, Math.min(byWords.best, 1)),
      entries: [...byTitle.found, ...byWords.found].map(asEntry),
    },
    {
      title: "Groups",
      best: ofGroups.best,
      entries: ofGroups.found.map(({ group, name, members }) => ({
        key: `group ${group} ${name}`,
        title: name || "none",
        icon: <TypeDot type="Carrier" />,
        hint: BUILT_IN[group]?.title ?? group,
        run: (add: boolean) =>
          members === 0 && group === "carrier" ? select([{ type: "Carrier", name }], add) : selectGroup(group, name, add),
      })),
    },
    {
      title: "Composites",
      best: ofComposites.best,
      entries: ofComposites.found.map(({ type, name }) => ({
        key: `composite ${name}`,
        title: name,
        icon: <TypeDot type="Composite" />,
        hint: type,
        run: (add: boolean) => {
          selectGroup("composite", name, add);
          show([{ type: "Composite", name }]);
        },
      })),
    },
    {
      title: "Components",
      best: ofItems.best,
      entries: ofItems.found.map(({ type, name }) => ({
        key: `${type} ${name}`,
        title: name,
        icon: <TypeDot type={type} of={[{ name }]} />,
        hint: type,
        run: (add: boolean) => {
          select([{ type, name }], add);
          if (hasPlace(type)) show([{ type, name }]);
        },
      })),
    },
  ];
  return sections.filter(({ entries }) => entries.length > 0).sort((a, b) => b.best - a.best);
}

/** Finds commands and components by what is typed. */
export function CommandPalette() {
  const open = usePalette((s) => s.open);
  // data-agent: step
  useCommands([{ title: "Show all commands", section: "Go to", keys: KEYS, run: openPalette }]);
  return open !== null && <Palette key={open} id={open} />;
}

function Palette({ id }: { id: number }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(0);
  const sections = useSections(query);
  const entries = sections.flatMap((section) => section.entries);
  const active = Math.min(at, entries.length - 1);

  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  /** At once, because the event `close` comes later, when the keys may have opened it again. */
  const close = () => {
    dialog.current?.close();
    closePalette(id);
  };
  useEffect(() => {
    // The title of a section comes into view with its first entry.
    if (active <= 0) list.current?.scrollTo({ top: 0 });
    else list.current?.querySelector("[aria-selected=true]")?.scrollIntoView({ block: "nearest" });
  }, [active, query]);

  const run = (entry: Entry | undefined, add: boolean) => {
    if (!entry) return;
    // The cursor goes back to where it was, before the command may move it.
    close();
    entry.run(add);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.nativeEvent.isComposing) return;
    const { key } = event;
    const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 8, PageUp: -8 }[key];
    if (step !== undefined && entries.length > 0) {
      const isPage = Math.abs(step) > 1;
      const next = active + step;
      setAt(
        isPage ? Math.max(0, Math.min(next, entries.length - 1)) : (next + entries.length) % entries.length,
      );
    } else if (key === "Enter") run(entries[active], event.ctrlKey || event.metaKey);
    else if (KEYS.some((keys) => isPressed(keys, event.nativeEvent))) {
      // Whoever holds the keys a little longer has just opened it.
      if (!event.repeat) close();
    }
    else return;
    event.preventDefault();
  };

  let index = -1;
  return (
    <dialog
      ref={dialog}
      className="palette"
      aria-label="Commands"
      data-agent="step"
      onCancel={close}
      onClose={() => closePalette(id)}
      onKeyDown={onKeyDown}
      // Only what is behind the window is the dialog itself.
      onClick={(e) => e.target === e.currentTarget && close()}
    >
      <div className="palette-field">
        <Search />
        <input
          data-agent="step"
          autoFocus
          role="combobox"
          aria-label="Find a command or a component"
          aria-expanded
          aria-controls="palette-list"
          aria-activedescendant={active >= 0 ? `palette-${active}` : undefined}
          placeholder="Find a command or a component"
          autoComplete="off"
          spellCheck={false}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setAt(0);
          }}
        />
      </div>
      <div id="palette-list" ref={list} className="palette-list" role="listbox" aria-label="Commands">
        {sections.map(({ title, entries }) => (
          <div key={title} role="group" aria-label={title}>
            <h3>{title}</h3>
            {entries.map((entry) => {
              index += 1;
              const mine = index;
              return (
                <div
                  // Each command names its own action, see `useCommands`.
                  data-agent="step select look_at.components"
                  key={entry.key}
                  id={`palette-${mine}`}
                  role="option"
                  aria-selected={mine === active}
                  onPointerMove={() => mine !== active && setAt(mine)}
                  onClick={(e) => run(entry, e.ctrlKey || e.metaKey)}
                >
                  {entry.icon}
                  <span className="name">{entry.title}</span>
                  {entry.hint && <small>{entry.hint}</small>}
                </div>
              );
            })}
          </div>
        ))}
        {entries.length === 0 && <p className="muted">Nothing fits “{query.trim()}”.</p>}
      </div>
    </dialog>
  );
}

/** For those who do not know the keys. */
export const PaletteButton = () => (
  <button data-agent="step" className="quiet palette-button" title="Find a command or a component" onClick={openPalette}>
    <Search /> <span>Search</span> <kbd>{keyLabel(KEYS[0]!)}</kbd>
  </button>
);
