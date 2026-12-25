import { Boxes, FolderInput, FolderOutput, Pencil, Plus, Search, Tag } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { CATALOGUE, TYPES } from "../../core/catalogue";
import { startDraft } from "../../core/draft";
import type { ComponentType, CompositeTypeInfo, GroupInfo, Item, Ref } from "../../core/generated";
import { act, select, useStore } from "../../core/store";
import { useTold } from "../../core/view";
import { TypeDot } from "../../ui/TypeDot";
import { Dialogs } from "./Dialogs";
import { Fold } from "./Fold";
import { Menu } from "./Menu";
import { edit, selectGroup, useEditing, useGroups } from "./groups";
import "./explorer.css";

/** A list shows this many entries at a time. */
const PAGE = 50;
/** Shorter lists of groups start open. */
const SHORT = 12;
/** Types whose components divide others into groups. */
const GROUP_TYPES: ComponentType[] = ["Bus", "Carrier", "GlobalConstraint"];
const ASSET_TYPES = TYPES.filter((type) => !GROUP_TYPES.includes(type));

export function Explorer() {
  const items = useStore((s) => s.items);
  const network = useStore((s) => s.session!.network);
  const [query, setQuery] = useState("");
  const groups = useGroups();
  const editing = useEditing((s) => s.editing);
  useTold("explorer", { find: query, editing });
  const wanted = query.trim().toLowerCase();
  const matches = (name: string) => name.toLowerCase().includes(wanted);
  const byType = useMemo(() => {
    const found = items.filter((item) => item.name.toLowerCase().includes(wanted));
    return Map.groupBy(found, (item) => item.type);
  }, [items, wanted]);

  const others = Object.entries(network.other_components);
  const carriers = groups?.groups.find(({ type }) => type === "Carrier");
  const added = groups?.groups.filter(({ type }) => type === null) ?? [];
  const composites = groups?.composite_types ?? [];
  const isSearching = wanted !== "";
  const list = (type: ComponentType) => (
    <TypeList
      key={type}
      type={type}
      items={byType.get(type) ?? []}
      count={network.counts[type]}
      isSearching={isSearching}
    />
  );
  const exists = (type: ComponentType) => network.counts[type] > 0;

  return (
    <nav aria-label="Components" key={network.id}>
      <div className="search">
        <Search />
        <input
          data-agent="get_components select"
          type="search"
          placeholder="Find"
          aria-label="Find a component"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>

      <Block
        title="Groups"
        menu={
          <Menu label="Add to the groups">
            {GROUP_TYPES.map((type) => (
              <AddType key={type} type={type} />
            ))}
            <button data-agent="edit_group" onClick={() => edit({ kind: "group" })}>
              <Tag /> New group …
            </button>
          </Menu>
        }
      >
        {list("Bus")}
        {network.counts.Carrier > 0 && (
          <GroupList
            group={carriers}
            name="carrier"
            items={byType.get("Carrier") ?? []}
            count={network.counts.Carrier}
            matches={matches}
            isSearching={isSearching}
          />
        )}
        {added.map((group) => (
          <GroupList
            key={group.name}
            group={group}
            name={group.name}
            count={group.total}
            matches={matches}
            isSearching={isSearching}
          />
        ))}
        {exists("GlobalConstraint") && list("GlobalConstraint")}
      </Block>

      <Block
        title="Assets"
        menu={
          <Menu label="Add to the assets">
            {ASSET_TYPES.filter((type) => !CATALOGUE[type].outdated).map((type) => (
              <AddType key={type} type={type} />
            ))}
            {composites.map(({ name }) => (
              <button
                key={name}
                data-agent="edit_composite"
                onClick={() => edit({ kind: "composite", type: name })}
              >
                <Boxes /> {name}
              </button>
            ))}
            <button data-agent="define_composite" onClick={() => edit({ kind: "type" })}>
              <Boxes /> New composite type …
            </button>
          </Menu>
        }
      >
        {ASSET_TYPES.filter(exists).map(list)}
        {!ASSET_TYPES.some(exists) && <p className="muted none">Nothing here yet.</p>}
        {composites.length > 0 && <h4>Composites</h4>}
        {composites.map((type) => (
          <CompositeList
            key={type.name}
            type={type}
            matches={matches}
            isSearching={isSearching}
          />
        ))}
      </Block>
      {others.length > 0 && (
        <p className="muted none">
          Not shown: {others.map(([type, count]) => `${count} ${type}`).join(", ")}. They are
          kept and still count in the optimization.
        </p>
      )}
      <Dialogs groups={groups} />
    </nav>
  );
}

function Block({ title, menu, children }: { title: string; menu: ReactNode; children: ReactNode }) {
  return (
    <section className="block" aria-label={title}>
      <header>
        <h3>{title}</h3>
        {menu}
      </header>
      {children}
    </section>
  );
}

const AddType = ({ type }: { type: ComponentType }) => (
  <button data-agent="create_components" onClick={() => startDraft(type)}>
    <TypeDot type={type} /> {type}
  </button>
);

function AddButton({ type }: { type: ComponentType }) {
  const draft = useStore((s) => s.draft?.type);
  if (CATALOGUE[type].outdated) return null;
  return (
    <button
      data-agent="create_components"
      className="quiet icon"
      title={`Add ${type}`}
      aria-label={`Add ${type}`}
      aria-pressed={draft === type}
      onClick={() => startDraft(type)}
    >
      <Plus />
    </button>
  );
}

/** The first entries, and those that `isKept` even beyond the end. */
function usePage<T>(all: T[], isKept: (entry: T) => boolean) {
  const [limit, setLimit] = useState(PAGE);
  const shown = all.filter((entry, index) => index < limit || isKept(entry));
  const more = shown.length < all.length && (
    <button data-agent="page" className="item more" onClick={() => setLimit(limit + 4 * PAGE)}>
      Show more of {all.length.toLocaleString()}
    </button>
  );
  return { shown, more };
}

/** Brings an entry into view when it is the only one that is selected. */
function useReveal(only: string | null) {
  const current = useRef<HTMLButtonElement>(null);
  // Without a list of what it depends on, because the entry may appear later.
  const done = useRef<string | null>(null);
  useEffect(() => {
    if (done.current === only) return;
    if (only !== null && !current.current) return;
    done.current = only;
    current.current?.scrollIntoView({ block: "nearest" });
  });
  return current;
}

function TypeList(props: { type: ComponentType; items: Item[]; count: number; isSearching: boolean }) {
  const { type, items, count, isSearching } = props;
  const selection = useStore((s) => s.session!.selection);
  const names = selection.filter((ref) => ref.type === type).map(({ name }) => name);
  const chosen = new Set(names);
  const only = selection.length === 1 && names.length === 1 ? names[0]! : null;
  const current = useReveal(only);
  const { shown, more } = usePage(items, ({ name }) => chosen.has(name));
  if (isSearching && items.length === 0) return null;
  return (
    <Fold
      id={type}
      title={
        <>
          <TypeDot type={type} /> <span className="name">{type}</span>
        </>
      }
      count={isSearching ? items.length : count}
      chosen={chosen.size}
      forced={isSearching || undefined}
      reveal={only}
      actions={<AddButton type={type} />}
    >
      {shown.map((item) => (
        <button
          data-agent="select"
          key={item.name}
          ref={item.name === only ? current : undefined}
          className="item"
          title={item.name}
          aria-pressed={chosen.has(item.name)}
          onClick={(e) => select([item], e.ctrlKey || e.metaKey)}
        >
          <span className="name">{item.name}</span>
        </button>
      ))}
      {more}
    </Fold>
  );
}

interface Entry {
  name: string;
  members: number;
  color?: string | undefined;
  title: string;
}

const text = (value: unknown) => (typeof value === "string" ? value : "");

/** A click on a label selects all that belongs to it. */
function GroupList(props: {
  name: string;
  group: GroupInfo | undefined;
  /** Set for carriers, which are components as well. */
  items?: Item[];
  count: number;
  matches: (name: string) => boolean;
  isSearching: boolean;
}) {
  const { name, group, items, count, matches, isSearching } = props;
  const selection = useStore((s) => s.session!.selection);
  const chosen = useStore((s) => s.session!.selected_group);
  const members = useMemo(
    () => new Map(group?.labels.map((label) => [label.name, label.members])),
    [group],
  );
  const all: Entry[] = items
    ? items.map(({ name, values }) => entry(name, values, members.get(name) ?? 0))
    : (group?.labels ?? []).map(({ name, values, members }) => entry(name, values, members));
  const found = all.filter((label) => matches(label.name) || matches(label.title));
  const own = selection.length === 1 && selection[0]!.type === "Carrier" && items ? selection[0]!.name : null;
  const active = chosen?.group === name ? chosen.label : own;
  const current = useReveal(active);
  const { shown, more } = usePage(found, (label) => label.name === active);
  if (isSearching && found.length === 0) return null;

  // Carriers and constraints do not belong to a group.
  const movable: Ref[] = selection.filter(({ type }) => type !== "Carrier" && type !== "GlobalConstraint");
  const canAssign = !items && movable.length > 0 && group?.keys.length === 0;
  const assign = (label: string | null) =>
    void act("assign_group", { group: name, label, components: movable });

  return (
    <Fold
      id={items ? "Carrier" : name}
      title={
        <>
          {items ? <TypeDot type="Carrier" /> : <Tag className="mark" />}{" "}
          <span className="name">{items ? "Carrier" : name}</span>
        </>
      }
      count={isSearching ? found.length : count}
      startsOpen={count <= SHORT}
      forced={isSearching || undefined}
      reveal={active}
      actions={
        items ? (
          <AddButton type="Carrier" />
        ) : (
          <button
            data-agent="edit_group"
            className="quiet icon"
            title={`Edit the group ${name}`}
            aria-label={`Edit the group ${name}`}
            onClick={() => edit({ kind: "group", name })}
          >
            <Pencil />
          </button>
        )
      }
    >
      {group?.problem && <p className="warning none">{group.problem}</p>}
      {shown.map((label) => (
        <div className="row" key={label.name}>
          <button
            data-agent="select_group"
            ref={label.name === active ? current : undefined}
            className="item"
            title={`${label.title}: select ${label.members.toLocaleString()}`}
            aria-label={label.name}
            aria-pressed={label.name === active}
            onClick={(e) => {
              const add = e.ctrlKey || e.metaKey;
              if (items && members.get(label.name) === 0) select([{ type: "Carrier", name: label.name }], add);
              else selectGroup(name, label.name, add);
            }}
          >
            <i className="swatch" style={{ background: label.color }} />
            <span className="name">{label.name}</span>
            <small>{label.members.toLocaleString()}</small>
          </button>
          {items && (
            <button
              data-agent="select"
              className="quiet icon"
              title={`Properties of ${label.name}`}
              aria-label={`Properties of ${label.name}`}
              onClick={() => select([{ type: "Carrier", name: label.name }])}
            >
              <Pencil />
            </button>
          )}
          {canAssign && (
            <button
              data-agent="assign_group"
              className="quiet icon"
              title={`Put the selection into ${label.name}`}
              aria-label={`Put the selection into ${label.name}`}
              onClick={() => assign(label.name)}
            >
              <FolderInput />
            </button>
          )}
        </div>
      ))}
      {more}
      {canAssign && !isSearching && (
        <button data-agent="assign_group.label" className="item more quiet-line" onClick={() => assign(null)}>
          <FolderOutput /> <span className="name">Take the selection out</span>
        </button>
      )}
    </Fold>
  );
}

const entry = (name: string, values: Item["values"], members: number): Entry => ({
  name,
  members,
  color: text(values.color) || undefined,
  title: text(values.nice_name) || name,
});

function CompositeList(props: {
  type: CompositeTypeInfo;
  matches: (name: string) => boolean;
  isSearching: boolean;
}) {
  const { type, matches, isSearching } = props;
  const chosen = useStore((s) => s.session!.selected_group);
  const active = chosen?.group === "composite" ? chosen.label : null;
  const found = type.composites.filter(({ name }) => matches(name));
  const isMine = found.some(({ name }) => name === active);
  const current = useReveal(isMine ? active : null);
  const { shown, more } = usePage(found, ({ name }) => name === active);
  if (isSearching && found.length === 0) return null;
  return (
    <Fold
      id={type.name}
      title={
        <>
          <Boxes className="mark" />{" "}
          <span className="name" title={type.description}>
            {type.name}
          </span>
        </>
      }
      count={found.length}
      forced={isSearching || undefined}
      reveal={isMine ? active : null}
      actions={
        <>
          <button
            data-agent="define_composite"
            className="quiet icon"
            title={`Edit the composite type ${type.name}`}
            aria-label={`Edit the composite type ${type.name}`}
            onClick={() => edit({ kind: "type", name: type.name })}
          >
            <Pencil />
          </button>
          <button
            data-agent="edit_composite"
            className="quiet icon"
            title={`Add ${type.name}`}
            aria-label={`Add ${type.name}`}
            onClick={() => edit({ kind: "composite", type: type.name })}
          >
            <Plus />
          </button>
        </>
      }
    >
      {type.problem && <p className="warning none">{type.problem}</p>}
      {shown.map(({ name, members }) => (
        <div className="row" key={name}>
          <button
            data-agent="select_group"
            ref={name === active ? current : undefined}
            className="item"
            title={`${name}: select its ${members} parts`}
            aria-label={name}
            aria-pressed={name === active}
            onClick={(e) => selectGroup("composite", name, e.ctrlKey || e.metaKey)}
          >
            <span className="name">{name}</span>
            <small>{members}</small>
          </button>
          <button
            data-agent="edit_composite"
            className="quiet icon"
            title={`Edit ${name}`}
            aria-label={`Edit ${name}`}
            onClick={() => edit({ kind: "composite", type: type.name, name })}
          >
            <Pencil />
          </button>
        </div>
      ))}
      {more}
    </Fold>
  );
}
