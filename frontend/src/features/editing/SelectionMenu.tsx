import { Boxes, Lightbulb, Pencil, SquareMousePointer, Tag, Trash2, X } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { CATALOGUE } from "../../core/catalogue";
import { useCommands } from "../../core/commands";
import { partsByComposite } from "../../core/composites";
import { endDraft } from "../../core/draft";
import { isOpen, openComposite, useOpenComposites } from "../../core/drawn";
import { editInTable, editSelected } from "../../core/edit";
import { explain } from "../../core/explained";
import { onlyGroup, selectGroup } from "../../core/groups";
import { areSelected, closeMenu, useMenu } from "../../core/menu";
import { act, choose, deleteSelected, sameRef, select, useStore } from "../../core/store";
import { useShortcut } from "../../ui/shortcuts";
import { TypeDot } from "../../ui/TypeDot";
import { extensions } from "./extend";
import "./menu.css";

/** Between the menu and the edge of the window. */
const EDGE = 8;

/** How long the selection may take until the menu opens. */
const PATIENCE = 3000;

/** What can be done with the selection, and the keys for it. */
export function SelectionMenu() {
  const opened = useMenu((s) => s.opened);
  const selection = useStore((s) => s.session!.selection);
  // data-agent: step select delete_components
  useShortcut(({ key }) => {
    const { draft } = useStore.getState();
    if (key === "Escape") {
      if (draft) endDraft();
      // The key closes what is open above the views first.
      else if (!document.querySelector(":popover-open")) select([]);
    }
    if (key === "Delete" && !draft) void deleteSelected();
  });
  // data-agent: show_table edit_composite
  useCommands([
    {
      title: "Edit the selection",
      section: "Go to",
      words: "table components properties values",
      keys: ["Mod+E"],
      run: editSelected,
    },
  ]);
  // The click that opens it may still be on its way to the selection.
  const isReady = useMemo(
    () => opened !== null && selection.length > 0 && areSelected(opened.items, selection),
    [opened, selection],
  );
  const shown = useRef<typeof opened>(null);
  useEffect(() => {
    if (!opened) return;
    if (isReady) return void (shown.current = opened);
    // It must not open later, when nobody expects it: not after something else was
    // selected, and not after the next click.
    if (shown.current === opened) return closeMenu();
    const timer = setTimeout(closeMenu, PATIENCE);
    // data-agent: step
    window.addEventListener("pointerdown", closeMenu, { capture: true });
    return () => {
      clearTimeout(timer);
      window.removeEventListener("pointerdown", closeMenu, { capture: true });
    };
  }, [opened, isReady]);
  if (!opened || !isReady) return null;
  return <Opened key={`${opened.x} ${opened.y}`} x={opened.x} y={opened.y} />;
}

function Opened({ x, y }: { x: number; y: number }) {
  const box = useRef<HTMLDivElement>(null);
  // The end of a layout effect comes while the menu is still in the page.
  useLayoutEffect(() => {
    const menu = box.current!;
    const stop = new AbortController();
    const { signal } = stop;
    const leave = (event: Event) => {
      if (!menu.contains(event.target as Node)) closeMenu();
    };
    // data-agent: step
    window.addEventListener("pointerdown", leave, { capture: true, signal });
    // data-agent: step
    window.addEventListener("wheel", leave, { capture: true, passive: true, signal });
    const onKey = (event: KeyboardEvent) => {
      const buttons = [...menu.querySelectorAll<HTMLElement>("button")];
      const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
      if (event.key !== "Escape" && !step) return;
      // The next Escape clears the selection.
      event.stopPropagation();
      event.preventDefault();
      if (!step) return closeMenu();
      const at = buttons.indexOf(document.activeElement as HTMLElement);
      buttons.at((at + step) % buttons.length)?.focus();
    };
    // data-agent: step
    window.addEventListener("keydown", onKey, { capture: true, signal });
    const before = document.activeElement;
    menu.focus();
    return () => {
      stop.abort();
      // Unless the user has gone elsewhere, such as into the table.
      if (menu.contains(document.activeElement) && before instanceof HTMLElement) before.focus({ preventScroll: true });
    };
  }, []);
  // Within the window, also when it grows.
  useLayoutEffect(() => {
    const { style, offsetWidth, offsetHeight } = box.current!;
    style.left = `${Math.max(EDGE, Math.min(x, window.innerWidth - offsetWidth - EDGE))}px`;
    style.top = `${Math.max(EDGE, Math.min(y, window.innerHeight - offsetHeight - EDGE))}px`;
  });
  return createPortal(
    <div ref={box} className="selection-menu" role="dialog" aria-label="Selection" tabIndex={-1}>
      <Content />
    </div>,
    document.body,
  );
}

const pluralOf = (count: number, type: keyof typeof CATALOGUE) =>
  `${count.toLocaleString()} ${count === 1 ? type.toLowerCase() : CATALOGUE[type].plural.replaceAll("_", " ")}`;

/** Does something and closes the menu. */
const done = (run: () => unknown) => () => {
  closeMenu();
  void run();
};

function Content() {
  const items = useStore((s) => s.items);
  const selection = useStore((s) => s.session!.selection);
  const group = useStore((s) => onlyGroup(s.session!));
  const count = useStore(({ session }) => session!.selected_groups.length + session!.selected_components.length);
  const hasResults = useStore((s) => s.results !== null);
  const more = useMemo(() => extensions(items, selection), [items, selection]);
  const only = selection.length === 1 ? selection[0]! : null;
  const composite = group?.group === "composite" ? group.label : null;
  const owner = only && items.find((item) => sameRef(item, only))?.composite;
  const types = [...Map.groupBy(selection, ({ type }) => type)];
  const title = only && !composite ? `${only.type} ${only.name}` : (group?.label ?? `${selection.length.toLocaleString()} selected`);
  return (
    <>
      <h2>{title}</h2>
      {count > 1 && <Picked />}
      {composite ? (
        <button data-agent="edit_composite" onClick={done(editSelected)}>
          <Pencil /> Edit its parameters …
        </button>
      ) : (
        types.map(([type, refs]) => (
          <button data-agent="show_table.type" key={type} onClick={done(() => editInTable(type))}>
            <Pencil /> {types.length === 1 ? "Edit in the table" : `Edit ${pluralOf(refs.length, type)} in the table`}
          </button>
        ))
      )}
      {hasResults && (
        <button data-agent="show_overview.explained" onClick={done(explain)}>
          <Lightbulb /> Explain the results
        </button>
      )}
      {composite && <Parts name={composite} />}
      {(more.length > 0 || owner) && <h3>Select</h3>}
      {owner && (
        <button data-agent="select.groups" onClick={done(() => selectGroup("composite", owner))}>
          <Boxes /> All of {owner}
        </button>
      )}
      {!composite &&
        more.map(({ label, items }) => (
          <button data-agent="select" key={label} onClick={done(() => select(items))}>
            <SquareMousePointer /> {label} <small>{items.length.toLocaleString()}</small>
          </button>
        ))}
      <hr />
      <button data-agent="delete_components" onClick={done(() => act("delete_components", { components: selection }))}>
        <Trash2 /> Delete …
      </button>
    </>
  );
}

function Parts({ name }: { name: string }) {
  const parts = useStore((s) => partsByComposite(s.items).get(name)?.length ?? 0);
  const isShown = isOpen(useOpenComposites(), name);
  return (
    <button
      data-agent="look_at.open_composites"
      title={isShown ? "The map and the schematic draw it as one element" : "The map and the schematic draw all of its parts"}
      onClick={done(() => openComposite(name, !isShown))}
    >
      <Boxes /> {isShown ? "Show as one element" : `Show its ${parts} parts`}
    </button>
  );
}

/** What the labels of the built-in groups are. */
const KINDS: Record<string, string> = {
  bus_carrier: "energy carrier",
  carrier: "technology",
  bus: "all at this bus",
  composite: "composite",
  composite_type: "all of this composite type",
};
/** More components than this are too many to look through at once. */
const PAGE = 24;

/** The items that were picked, to take each out again. */
function Picked() {
  const groups = useStore((s) => s.session!.selected_groups);
  const components = useStore((s) => s.session!.selected_components);
  const [limit, setLimit] = useState(PAGE);
  return (
    <ul className="picked" aria-label="Selected items">
      {groups.map(({ group, label }) => (
        <Chip
          key={`${group}/${label}`}
          name={label}
          kind={KINDS[group] ?? group}
          mark={group === "composite" || group === "composite_type" ? <TypeDot type="Composite" symbol /> : <Tag />}
          onOnly={() => selectGroup(group, label)}
          onRemove={() => choose({ groups: [{ group, label }], mode: "remove" })}
        />
      ))}
      {components.slice(0, limit).map((ref) => (
        <Chip
          key={`${ref.type} ${ref.name}`}
          name={ref.name}
          kind={ref.type}
          mark={<TypeDot type={ref.type} symbol of={[ref]} />}
          onOnly={() => select([ref])}
          onRemove={() => choose({ components: [ref], mode: "remove" })}
        />
      ))}
      {components.length > limit && (
        <li>
          <button data-agent="page" className="link" onClick={() => setLimit(limit + 4 * PAGE)}>
            {(components.length - limit).toLocaleString()} more
          </button>
        </li>
      )}
    </ul>
  );
}

function Chip(props: { name: string; kind: string; mark: ReactNode; onOnly: () => void; onRemove: () => void }) {
  const { name, kind, mark, onOnly, onRemove } = props;
  // What the menu was opened for may not be selected any more, and it stays open.
  const stay = (run: () => void) => ({ currentTarget }: MouseEvent<HTMLElement>) => {
    // The button may go away, and the cursor stays in the menu.
    currentTarget.closest<HTMLElement>(".selection-menu")?.focus();
    useMenu.setState(({ opened }) => ({ opened: opened && { ...opened, items: [] } }));
    run();
  };
  return (
    <li className="chip">
      <button data-agent="select" title={`${kind}: select only ${name}`} onClick={stay(onOnly)}>
        {mark} <span>{name}</span>
      </button>
      <button
        data-agent="select.mode"
        className="quiet icon"
        title={`Take ${name} out`}
        aria-label={`Take ${name} out`}
        onClick={stay(onRemove)}
      >
        <X />
      </button>
    </li>
  );
}
