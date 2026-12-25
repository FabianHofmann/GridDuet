import { ChevronRight, FolderInput, FolderOutput, Pencil, Tag } from "lucide-react";
import { useMemo, type CSSProperties, type ReactNode, type Ref as ElementRef } from "react";
import { useKept } from "../../core/kept";
import type { GroupInfo, Item, Ref } from "../../core/generated";
import { act, select, useStore } from "../../core/store";
import { TypeDot } from "../../ui/TypeDot";
import { AddButton } from "./AddButton";
import { Fold } from "./Fold";
import { edit, selectGroup, useInside } from "../../core/groups";
import { usePage, useReveal } from "./lists";

/** Shorter lists of groups start open. */
const SHORT = 12;
/** The groups that every network has. PyPSA calls both of them carriers. */
const BUILT_IN: Record<string, { title: string; hint: string }> = {
  bus_carrier: { title: "Energy carrier", hint: "What the buses carry, such as electricity or hydrogen" },
  carrier: { title: "Technology", hint: "The carrier of generators, links and all else that is no bus" },
};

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
  const items = useStore((s) => s.items);
  const selection = useStore((s) => s.session!.selection);
  const chosen = useStore((s) => s.session!.selected_group);
  const carriers = useMemo(
    () => new Map(items.filter(({ type }) => type === "Carrier").map((item) => [item.name, item])),
    [items],
  );
  const all = group.labels.map((label) => {
    const values: Item["values"] = builtIn ? (carriers.get(label.name)?.values ?? {}) : label.values;
    return { ...label, color: text(values.color), title: text(values.nice_name) || label.name };
  });
  const found = all.filter((label) => matches(label.name) || matches(label.title));
  const only = builtIn && selection.length === 1 && selection[0]!.type === "Carrier" ? selection[0]!.name : null;
  const own = all.some((label) => label.name === only) ? only : null;
  const active = chosen?.group === name ? chosen.label : own;
  const current = useReveal(active);
  const { shown, more } = usePage(found, (label) => label.name === active);
  if (isSearching && found.length === 0) return null;

  // Carriers and constraints do not belong to a group.
  const movable: Ref[] = selection.filter(({ type }) => type !== "Carrier" && type !== "GlobalConstraint");
  const canAssign = !builtIn && movable.length > 0 && group.keys.length === 0;
  const assign = (label: string | null) =>
    void act("assign_group", { group: name, label, components: movable });

  return (
    <Fold
      id={builtIn?.title ?? name}
      title={
        <>
          {builtIn ? <TypeDot type="Carrier" /> : <Tag className="mark" />}{" "}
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
          isActive={label.name === active}
          current={label.name === active ? current : undefined}
        >
          {builtIn && carriers.has(label.name) && (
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
          data-agent="select_group"
          ref={current}
          className="item"
          title={`${label.title ?? name}: select ${members.toLocaleString()}`}
          aria-label={name}
          aria-pressed={isActive}
          onClick={(e) => {
            const add = e.ctrlKey || e.metaKey;
            if (members === 0 && group === "carrier") select([{ type: "Carrier", name }], add);
            else selectGroup(group, name, add);
          }}
        >
          {group === "bus" ? (
            <TypeDot type="Bus" />
          ) : (
            <i className="swatch" style={{ background: label.color || undefined }} />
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
  const chosen = useStore((s) => s.session!.selected_group);
  const selected = useMemo(() => new Set(selection.map(({ type, name }) => `${type}/${name}`)), [selection]);
  const labels = usePage(inside?.labels ?? [], () => false);
  const components = usePage(inside?.components ?? [], () => false);
  return (
    <>
      {labels.shown.map((child) => (
        <Branch
          key={`${child.group}/${child.name}`}
          group={child.group}
          label={child}
          path={path}
          depth={depth}
          isActive={isChosen || (chosen?.group === child.group && chosen.label === child.name)}
        />
      ))}
      {labels.more}
      {components.shown.map(({ type, name }) => (
        <button
          data-agent="select"
          key={`${type}/${name}`}
          className="item leaf"
          style={indent(depth)}
          title={`${type} ${name}`}
          aria-pressed={selected.has(`${type}/${name}`)}
          onClick={(e) => select([{ type, name }], e.ctrlKey || e.metaKey)}
        >
          <TypeDot type={type} />
          <span className="name">{name}</span>
        </button>
      ))}
      {components.more}
    </>
  );
}
