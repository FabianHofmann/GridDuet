import { Boxes, Pencil, Plus, Search, Table2, Tag } from "lucide-react";
import { useMemo, useRef, useState, type ReactNode } from "react";
import { CATALOGUE, COMPONENT_TYPES } from "../../core/catalogue";
import { useArea } from "../../core/area";
import { useCommands } from "../../core/commands";
import { startDraft } from "../../core/draft";
import type { ComponentType, CompositeTypeInfo, Item } from "../../core/generated";
import { withKeys } from "../../core/keys";
import { LISTS, openLeft, showList, useLeft, useList, type List } from "../../core/left";
import { openMenu } from "../../core/menu";
import { openPanel, useFocusRequest } from "../../core/opened";
import { showType } from "../../core/edit";
import { hasWords } from "../../core/search";
import { chooseListed, select, useStore } from "../../core/store";
import { useTold } from "../../core/view";
import { TypeDot } from "../../ui/TypeDot";
import { Dialogs } from "./Dialogs";
import { AddButton } from "./AddButton";
import { Fold } from "./Fold";
import { GroupList } from "./GroupList";
import { Menu } from "../../ui/Menu";
import { edit, onlyGroup, selectGroup, useEditing, useGroups, useIsWhole } from "../../core/groups";
import { useOnly, usePage, useReveal } from "./lists";
import { moveInList } from "./moveInList";
import "./explorer.css";

/** The keys that go to this panel. */
const FIND = "Mod+F";

export function Explorer() {
  const items = useStore((s) => s.items);
  const network = useStore((s) => s.session!.network);
  const [query, setQuery] = useState("");
  const groups = useGroups();
  const find = useRef<HTMLInputElement>(null);
  const switches = useRef<HTMLDivElement>(null);
  const editing = useEditing((s) => s.editing);
  useTold("explorer", { find: query, editing });
  const wanted = query.trim().toLowerCase();
  const matches = (name: string) => hasWords(wanted, name);
  const byType = useMemo(() => {
    const found = items.filter((item) => hasWords(wanted, item.name));
    return Map.groupBy(found, (item) => item.type);
  }, [items, wanted]);

  const others = Object.entries(network.other_components).filter(([type]) => type !== "Shape");
  // Buses are the second level of the energy carriers, so they need no list of their own.
  const shown = groups?.groups.filter(({ name, type, total }) => type === null || (name !== "bus" && total > 0));
  const composites = groups?.composite_types ?? [];
  const addable = COMPONENT_TYPES.filter((type) => !CATALOGUE[type].outdated);
  // data-agent: get_components get_groups create_components edit_group edit_composite define_composite
  useCommands([
    {
      title: "Groups and components",
      section: "Go to",
      words: "find search explorer",
      keys: [FIND],
      run: () => {
        // The outline has nothing to find components in.
        if (isOutline) showList("groups");
        openLeft();
        find.current?.select();
      },
    },
    ...[...addable, "Carrier" as const].map((type) => ({
      title: `Add ${type}`,
      section: "Add" as const,
      words: "new create",
      run: () => startDraft(type),
    })),
    { title: "Add group …", section: "Add", words: "new create", run: () => edit({ kind: "group" }) },
    ...composites.map(({ name }) => ({
      title: `Add ${name} …`,
      section: "Add" as const,
      words: "new create composite",
      run: () => edit({ kind: "composite", type: name }),
    })),
    { title: "Add composite type …", section: "Add", words: "new create", run: () => edit({ kind: "type" }) },
  ]);
  const isSearching = wanted !== "";
  const isFolded = useLeft((s) => s.isFolded);
  const chosenList = useList();
  useFocusRequest(isFolded ? undefined : chosenList, () => {
    switches.current?.querySelector<HTMLElement>("[aria-pressed=true]")?.focus();
    return true;
  });
  const { selected_groups: pickedGroups, selected_components: picked } = useStore((s) => s.session!);
  // Carriers are listed among the groups, and limits in *Optimization*.
  const marks: Record<List, boolean> = {
    outline: false,
    groups: pickedGroups.some(({ group }) => group !== "composite") || picked.some(({ type }) => type === "Carrier"),
    component_lists:
      pickedGroups.some(({ group }) => group === "composite") ||
      picked.some(({ type }) => type !== "Carrier" && type !== "GlobalConstraint"),
  };
  const isReport = useArea(({ group }) => group === "report");
  const isOutline = chosenList === "outline";
  /** What is searched for can be in both. */
  const isShown = (list: List) => isSearching || list === chosenList;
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

  const groupsMenu = (
    <Menu label="Add to the groups">
      <AddType type="Carrier" />
      <button data-agent="edit_group" onClick={() => edit({ kind: "group" })}>
        <Tag /> New group …
      </button>
    </Menu>
  );
  const componentsMenu = (
    <Menu label="Add to the components">
      {addable.map((type) => (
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
  );

  return (
    <nav
      aria-label="Groups and components"
      key={network.id}
      data-agent="page get_groups.label"
      onKeyDown={moveInList}
    >
      <div className="lists">
        <div className="switch" role="group" aria-label="Lists" ref={switches}>
          {(Object.keys(LISTS) as List[]).filter((key) => key !== "outline" || isReport).map((key) => (
            <button
              data-agent="open_panel.panel"
              key={key}
              aria-pressed={key === chosenList}
              onClick={() => {
                showList(key);
                setQuery("");
              }}
            >
              {LISTS[key]}
              {marks[key] && key !== chosenList && <i className="new" role="img" aria-label="has the selection" title="Something in it is selected" />}
            </button>
          ))}
        </div>
        {chosenList === "groups" && groupsMenu}
        {chosenList === "component_lists" && componentsMenu}
      </div>
      <div className="search" hidden={isOutline}>
        <Search />
        <input
          data-agent="get_components select"
          ref={find}
          title={withKeys("Find a component", FIND)}
          type="search"
          placeholder="Filter these lists"
          aria-label="Find a component"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>

      <div className="entries-box" hidden={isOutline}>
        {isShown("groups") && (
          <Block title="Groups" hasTitle={isSearching}>
            {shown?.map((group) => (
              <GroupList key={group.name} group={group} matches={matches} isSearching={isSearching} />
            ))}
            {shown?.length === 0 && <p className="muted none">Nothing here yet.</p>}
          </Block>
        )}

        {isShown("component_lists") && (
          <Block title="Components" hasTitle={isSearching}>
            {COMPONENT_TYPES.filter(exists).map(list)}
            {!COMPONENT_TYPES.some(exists) && <p className="muted none">Nothing here yet.</p>}
            {composites.length > 0 && (
              <div className="row heading">
                <h4>Composites</h4>
                <button
                  data-agent="open_panel.panel"
                  className="quiet icon"
                  title="Compare the composites"
                  aria-label="Compare the composites"
                  onClick={() => openPanel("composites")}
                >
                  <Table2 />
                </button>
              </div>
            )}
            {composites.map((type) => (
              <CompositeList
                key={type.name}
                type={type}
                matches={matches}
                isSearching={isSearching}
              />
            ))}
          </Block>
        )}
        {others.length > 0 && (
          <p className="muted none">
            Not shown: {others.map(([type, count]) => `${count} ${type}`).join(", ")}. They are
            kept and still count in the optimization.
          </p>
        )}
      </div>
      <Dialogs groups={groups} />
    </nav>
  );
}

/** The title is only needed where both lists are shown. */
function Block({ title, hasTitle, children }: { title: string; hasTitle: boolean; children: ReactNode }) {
  return (
    <section className="list" aria-label={title}>
      {hasTitle && <h3>{title}</h3>}
      {children}
    </section>
  );
}

const AddType = ({ type }: { type: ComponentType }) => (
  <button data-agent="create_components" onClick={() => startDraft(type)}>
    <TypeDot type={type} /> {type}
  </button>
);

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
      onToggle={() => showType(type)}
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
          onClick={(e) => chooseListed({ components: [item] }, e)}
          onContextMenu={(e) => openMenu(e, [item], () => select([item]))}
        >
          <TypeDot type={type} of={[item]} /> <span className="name">{item.name}</span>
        </button>
      ))}
      {more}
    </Fold>
  );
}

function CompositeList(props: {
  type: CompositeTypeInfo;
  matches: (name: string) => boolean;
  isSearching: boolean;
}) {
  const { type, matches, isSearching } = props;
  const isWhole = useIsWhole();
  const onlyComposite = useStore((s) => onlyGroup(s.session!)?.group === "composite");
  const active = useOnly();
  const found = type.composites.filter(({ name }) => matches(name));
  const isMine = active !== null && onlyComposite && found.some(({ name }) => name === active);
  const current = useReveal(isMine ? active : null);
  const { shown, more } = usePage(found, ({ members }) => isWhole(members));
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
      chosen={found.filter(({ members }) => isWhole(members)).length}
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
            data-agent="select.groups"
            ref={isMine && name === active ? current : undefined}
            className="item"
            title={`${name}: select its ${members.length} parts`}
            aria-label={name}
            aria-pressed={isWhole(members)}
            onClick={(e) => chooseListed({ groups: [{ group: "composite", label: name }] }, e, members)}
            onContextMenu={(e) => openMenu(e, members, () => selectGroup("composite", name))}
          >
            <span className="name">{name}</span>
            <small>{members.length}</small>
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
