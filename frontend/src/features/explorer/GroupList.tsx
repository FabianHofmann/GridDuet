import { Boxes, ChevronRight, FolderInput, FolderOutput, Pencil, Tag } from "lucide-react";
import { useMemo, type CSSProperties, type ReactNode, type Ref as ElementRef } from "react";
import { visible } from "../../core/colors";
import { refKey } from "../../core/catalogue";
import { partsByComposite } from "../../core/composites";
import { useKept } from "../../core/kept";
import type { GroupInfo, Item, Ref } from "../../core/generated";
import { act, chooseListed, select, useStore } from "../../core/store";
import { TypeDot } from "../../ui/TypeDot";
import { AddButton } from "./AddButton";
import { Fold } from "./Fold";
import { editInTable } from "../../core/edit";
import { openMenu } from "../../core/menu";
import { BUILT_IN, edit, selectGroup, useInside, usePicked } from "../../core/groups";
import { useOnly, usePage, useReveal } from "./lists";
import { toAssign } from "./toAssign";

/** Shorter lists of groups start open. */
const SHORT = 12;

const text = (value: unknown) => (typeof value === "string" ? value : "");
const indent = (depth: number) => ({ "--depth": depth }) as CSSProperties;

/** A click on a label selects all that belongs to it. The arrow opens the next level. */
export function GroupList(props: {
  group: GroupInfo;
  matches: (name: string) => boolean;
  isSearching: boolean;
}) {
  const { group, matches, isSearching } = props;
  const { name } = group;
  const builtIn = BUILT_IN[name];
  const isComposites = name === "composite_type";
  const items = useStore((s) => s.items);
  const session = useStore((s) => s.session!);
  const { selection } = session;
  const picked = usePicked(name);
  const only = useOnly();
  const carriers = useMemo(
    () => new Map(items.filter(({ type }) => type === "Carrier").map((item) => [item.name, item])),
    [items],
  );
  const all = group.labels.map((label) => {
    const values: Item["values"] = group.type === "Carrier" ? (carriers.get(label.name)?.values ?? {}) : label.values;
    return { ...label, color: text(values.color), title: text(values.nice_name) || label.name };
  });
  const found = all.filter((label) => matches(label.name) || matches(label.title));
  // Its table of properties belongs to a carrier that is selected as a component.
  const own = new Set(group.type === "Carrier" ? selection.filter(({ type }) => type === "Carrier").map((ref) => ref.name) : []);
  const isActive = (label: { name: string }) => picked.has(label.name) || own.has(label.name);
  const active = only && isActive({ name: only }) && all.some((label) => label.name === only) ? only : null;
  const current = useReveal(active);
  const { shown, more } = usePage(found, isActive);
  if (isSearching && found.length === 0) return null;

  const movable = toAssign(session);
  const canAssign = !builtIn && movable.length > 0 && group.keys.length === 0;
  const assign = (label: string | null) =>
    void act("assign_group", { group: name, label, components: movable });

  return (
    <Fold
      id={builtIn?.title ?? name}
      title={
        <>
          {isComposites ? (
            <Boxes className="mark" />
          ) : builtIn ? (
            <TypeDot type="Carrier" />
          ) : (
            <Tag className="mark" />
          )}{" "}
          <span className="name" title={builtIn?.hint}>
            {builtIn?.title ?? name}
          </span>
        </>
      }
      count={isSearching ? found.length : group.total}
      startsOpen={group.total <= SHORT}
      forced={isSearching || undefined}
      reveal={active}
      actions={
        builtIn ? (
          // A new carrier is listed there until a bus uses it.
          name === "carrier" && <AddButton type="Carrier" />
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
      {group.problem && <p className="warning none">{group.problem}</p>}
      {shown.map((label) => (
        <Branch
          key={label.name}
          group={name}
          label={label}
          path={name}
          depth={0}
          isActive={isActive(label)}
          current={label.name === active ? current : undefined}
        >
          {group.type === "Carrier" && carriers.has(label.name) && (
            <button
              data-agent="show_table"
              className="quiet icon"
              title={`Edit ${label.name} in the table`}
              aria-label={`Edit ${label.name}`}
              onClick={() => {
                select([{ type: "Carrier", name: label.name }]);
                editInTable("Carrier", label.name);
              }}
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
        </Branch>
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

interface Label {
  name: string;
  members: number;
  has_inside: boolean;
  color: string;
  title?: string;
  unit?: string;
}

/** One label of the tree. What is inside is loaded when it opens. */
function Branch(props: {
  group: string;
  label: Label;
  /** The labels above it, because a bus can be at several places. */
  path: string;
  depth: number;
  isActive: boolean;
  current?: ElementRef<HTMLButtonElement> | undefined;
  /** Buttons at the end of the row. */
  children?: ReactNode;
}) {
  const { group, label, depth, isActive, current, children } = props;
  const { name, members, unit, has_inside: opens } = label;
  const path = `${props.path}/${name}`;
  const [isOpen, setOpen] = useKept(`explorer ${path}`, false);
  return (
    <>
      <div className="row branch" style={indent(depth)}>
        <button
          data-agent="get_groups.label"
          className="quiet open"
          aria-expanded={isOpen && opens}
          aria-label={`What is in ${name}`}
          disabled={!opens}
          onClick={() => setOpen(!isOpen)}
        >
          <ChevronRight className="chevron" />
        </button>
        <button
          data-agent="select.groups"
          ref={current}
          className="item"
          title={`${label.title ?? name}: select ${members.toLocaleString()}`}
          aria-label={name}
          aria-pressed={isActive}
          onClick={(e) => {
            const isUnused = members === 0 && group === "carrier";
            chooseListed(
              isUnused ? { components: [{ type: "Carrier", name }] } : { groups: [{ group, label: name }] },
              e,
            );
          }}
        >
          {group === "bus" ? (
            <TypeDot type="Bus" />
          ) : group === "composite_type" ? (
            <TypeDot type="Composite" />
          ) : (
            <i className="swatch" style={{ background: label.color ? visible(label.color) : undefined }} />
          )}
          <span className="name">{name}</span>
          {unit && <span className="unit">{unit}</span>}
          <small>{members.toLocaleString()}</small>
        </button>
        {children}
      </div>
      {isOpen && opens && <InsideOf group={group} label={name} path={path} depth={depth + 1} isChosen={isActive} />}
    </>
  );
}

function InsideOf(props: {
  group: string;
  label: string;
  path: string;
  depth: number;
  /** The label is selected, and so is all that is inside. */
  isChosen: boolean;
}) {
  const { group, label, path, depth, isChosen } = props;
  const inside = useInside(group, label);
  const selection = useStore((s) => s.session!.selection);
  const picked = useStore((s) => s.session!.selected_groups);
  const selected = useMemo(() => new Set(selection.map(refKey)), [selection]);
  const labels = usePage(inside?.labels ?? [], () => false);
  const items = useStore((s) => s.items);
  /** At a bus, the parts of a composite are one entry. The buses inside have their own. */
  const entries = useMemo(() => {
    const found = inside?.components ?? [];
    if (group !== "bus") return found;
    const parts = partsByComposite(items);
    const owner = new Map([...parts.values()].flat().map((part) => [refKey(part), part.composite!]));
    const isInside = owner.get(refKey({ type: "Bus", name: label }));
    const seen = new Set<string>();
    return found.flatMap((ref): (Ref | Item[])[] => {
      const composite = owner.get(refKey(ref));
      if (composite === undefined || composite === isInside) return [ref];
      if (seen.has(composite)) return [];
      seen.add(composite);
      return [parts.get(composite)!];
    });
  }, [inside, items, group, label]);
  const components = usePage(entries, () => false);
  return (
    <>
      {labels.shown.map((child) =>
        child.group === "composite" ? (
          <Composite
            key={child.name}
            parts={partsByComposite(items).get(child.name) ?? []}
            path={path}
            depth={depth}
            selected={selected}
          />
        ) : (
          <Branch
            key={`${child.group}/${child.name}`}
            group={child.group}
            label={child}
            path={path}
            depth={depth}
            isActive={isChosen || picked.some((one) => one.group === child.group && one.label === child.name)}
          />
        ),
      )}
      {labels.more}
      {components.shown.map((entry) =>
        Array.isArray(entry) ? (
          <Composite key={entry[0]!.composite} parts={entry} path={path} depth={depth} selected={selected} />
        ) : (
          <Leaf key={refKey(entry)} item={entry} depth={depth} selected={selected} />
        ),
      )}
      {components.more}
    </>
  );
}

interface LeafProps {
  depth: number;
  selected: Set<string>;
}

function Leaf({ item: { type, name }, depth, selected }: LeafProps & { item: Ref }) {
  return (
    <button
      data-agent="select"
      className="item leaf"
      style={indent(depth)}
      title={`${type} ${name}`}
      aria-pressed={selected.has(refKey({ type, name }))}
      onClick={(e) => chooseListed({ components: [{ type, name }] }, e)}
      onContextMenu={(e) => openMenu(e, [{ type, name }], () => select([{ type, name }]))}
    >
      <TypeDot type={type} />
      <span className="name">{name}</span>
    </button>
  );
}

/** A composite at one of its buses or in its type, which opens to all of its parts. */
function Composite({ parts, path, depth, selected }: LeafProps & { parts: Item[]; path: string }) {
  const { composite: name = "", composite_type: kind } = parts[0] ?? {};
  const [isOpen, setOpen] = useKept(`explorer ${path}/composite ${name}`, false);
  // The list of its type can be newer than that of the components.
  if (parts.length === 0) return null;
  return (
    <>
      <div className="row branch" style={indent(depth)}>
        <button
          data-agent="get_groups"
          className="quiet open"
          aria-expanded={isOpen}
          aria-label={`Parts of ${name}`}
          onClick={() => setOpen(!isOpen)}
        >
          <ChevronRight className="chevron" />
        </button>
        <button
          data-agent="select.groups"
          className="item"
          title={`${kind} ${name}: select ${parts.length} parts`}
          aria-label={name}
          aria-pressed={parts.every((part) => selected.has(refKey(part)))}
          onClick={(e) => chooseListed({ groups: [{ group: "composite", label: name }] }, e, parts)}
          onContextMenu={(e) => openMenu(e, parts, () => selectGroup("composite", name))}
        >
          <TypeDot type="Composite" />
          <span className="name">{name}</span>
          <small>{parts.length.toLocaleString()}</small>
        </button>
      </div>
      {isOpen &&
        parts.map((part) => (
          <Leaf key={refKey(part)} item={part} depth={depth + 1} selected={selected} />
        ))}
    </>
  );
}
