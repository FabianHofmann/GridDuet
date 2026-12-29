import { ArrowDown, ArrowUp, Check } from "lucide-react";
import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ClipboardEvent,
  type KeyboardEvent,
  type MouseEvent,
} from "react";
import { flushSync } from "react-dom";
import { CATALOGUE, COMPONENT_TYPES, GROUP_TYPES, isBusAttribute, TYPES } from "../../core/catalogue";
import type { Attribute, ComponentType, Item, ValueChange } from "../../core/generated";
import { useEdited, useListedType } from "../../core/edit";
import { selectGroup } from "../../core/groups";
import { keep, recall, useKept } from "../../core/kept";
import { SIGNS, type Kind } from "../../core/preview";
import { hasWords } from "../../core/search";
import { openMenu } from "../../core/menu";
import { leaveField, useRequest } from "../../core/opened";
import { act, choose, inputsVersion, loadSchema, select, useStore } from "../../core/store";
import { editedScenario } from "../../core/parts";
import { useTold } from "../../core/view";
import { BulkBar } from "./BulkBar";
import { compare, COMPOSITE, parseBlock, toValue, valueOf } from "./cells";
import { AttributeName, inWords } from "../../ui/AttributeName";
import { format, side } from "../../ui/values";
import { openSeries } from "./series";
import "./table.css";

/** No attribute has this name. */
const ALL = "*";
const ROW = 32;
/** The width of the column that selects rows. */
const PICK = 28;
/** Rows above and below the visible ones, so that scrolling shows no gaps. */
const SPARE = 10;
/** New components that the agent proposes. The bar with the proposal counts them all. */
const MOST_ADDED = 200;

interface Sorting {
  by: string;
  down: boolean;
}

/** If the filter finds an item by its name, composite, carrier or bus. */
function matches({ name, composite, values }: Item, query: string) {
  if (!query) return true;
  const buses = Object.entries(values).flatMap(([key, value]) => (isBusAttribute(key) ? value : []));
  return hasWords(query, [name, composite, values.carrier, ...buses].map((text) => String(text ?? "")).join("\n"));
}

/** All components of one type, to edit like a spreadsheet. */
export default function TableView() {
  const network = useStore((s) => s.session!.network.id);
  return <OfNetwork key={network} />;
}

/** What it shows stays for each network, also while another tab is open. */
function OfNetwork() {
  const network = useStore((s) => s.session!.network.id);
  const counts = useStore((s) => s.session!.network.counts);
  const selection = useStore((s) => s.session!.selection);
  const selected = JSON.stringify(selection.map(({ type, name }) => [type, name]));
  const [kept, keepType] = useKept<{ type: ComponentType; selected: string } | null>("table type", null);
  // A selection from another view since then counts more.
  const [type, showType] = useState<ComponentType>(
    () =>
      (kept?.selected === selected || selection.length === 0 ? kept?.type : null) ??
      selection[0]?.type ??
      TYPES.find((t) => counts[t] > 0 && t !== "Bus") ??
      "Bus",
  );
  const setType = (next: ComponentType) => {
    showType(next);
    keepType({ type: next, selected });
  };
  const [typed, setQuery] = useKept("table filter", "");
  const query = typed.trim().toLowerCase();
  // Follow a selection from another view.
  const chosenType = new Set(selection.map((ref) => ref.type)).size === 1 && selection[0]!.type;
  const before = useRef(selected);
  useEffect(() => {
    // The type at the start is chosen above.
    if (before.current === selected) return;
    before.current = selected;
    keepType({ type, selected });
    // But not while the user types in a cell.
    if (chosenType && !document.activeElement?.closest(".grid-box")) setType(chosenType);
  }, [selected]);
  // Follow the lists on the left, but not what was used there before the table opened.
  const listed = useListedType();
  const followed = useRef(listed.count);
  useEffect(() => {
    if (followed.current === listed.count) return;
    followed.current = listed.count;
    if (listed.type) setType(listed.type);
  }, [listed]);
  /** Changes when the agent has set up the table of a type. */
  const [setups, setSetups] = useState(0);
  useRequest("show_table", (request) => {
    leaveField();
    setType(request.type);
    setQuery(request.filter ?? "");
    keep(columnsOf(request.type), network, request.columns ?? []);
    keep(sortingOf(request.type), network, request.sort_by ? { by: request.sort_by, down: request.descending ?? false } : null);
    setSetups((count) => count + 1);
  });

  const items = useStore((s) => s.items);
  /** The selected rows. Those that the filter hides stay as they are. */
  const chosen = useMemo(() => {
    const names = new Set(selection.filter((ref) => ref.type === type).map(({ name }) => name));
    if (names.size === 0) return [];
    const found = items.filter((item) => item.type === type && names.has(item.name) && matches(item, query));
    return found.map(({ name }) => ({ type, name }));
  }, [selection, items, type, query]);
  // Another component can have the name later.
  useEffect(() => {
    const refused = refusedIn(network);
    if (refused.size === 0) return;
    const names = new Set(items.map((item) => `${item.type} ${item.name}`));
    for (const [place, { of }] of refused) if (!names.has(of)) refused.delete(place);
  }, [items]);
  const edited = useEdited((s) => s.row);
  useEffect(() => {
    if (!edited) return;
    setType(edited.type);
    setQuery("");
  }, [edited]);

  return (
    <section className="view table-view" aria-label="Table of components">
      <div className="table-bar">
        <select
          data-agent="show_table.type"
          aria-label="Component type"
          value={type}
          onChange={(e) => setType(e.target.value as ComponentType)}
        >
          {Object.entries({ Components: COMPONENT_TYPES, Groups: GROUP_TYPES }).map(([title, types]) => {
            const shown = types.filter((t) => counts[t] > 0 || t === type);
            return (
              shown.length > 0 && (
                <optgroup key={title} label={title}>
                  {shown.map((t) => (
                    <option key={t} value={t}>
                      {t} ({counts[t]})
                    </option>
                  ))}
                </optgroup>
              )
            );
          })}
        </select>
        <input
          data-agent="show_table.filter"
          type="search"
          placeholder="Filter by name, bus, carrier …"
          aria-label="Filter"
          value={typed}
          onChange={(e) => setQuery(e.target.value)}
        />
        <span className="spacer" />
        {chosen.length > 0 && (
          <button data-agent="delete_components" onClick={() => act("delete_components", { components: chosen })}>
            Delete the selected {chosen.length.toLocaleString()} …
          </button>
        )}
      </div>
      <Table
        key={`${type} ${setups}`}
        type={type}
        query={query}
      />
    </section>
  );
}

const columnsOf = (type: ComponentType) => `table columns ${type}`;
const sortingOf = (type: ComponentType) => `table sorting ${type}`;

function Table({ type, query }: { type: ComponentType; query: string }) {
  const items = useStore((s) => s.items);
  const version = useStore((s) => inputsVersion(s.session!));
  const schema = useStore((s) => s.schemas[type]);
  const selection = useStore((s) => s.session!.selection);
  const [added, setAdded] = useKept<string[]>(columnsOf(type), []);
  const [sorting, setSorting] = useKept<Sorting | null>(sortingOf(type), null);
  const [note, setNote] = useState("");
  useEffect(() => void loadSchema(type), [type, version]);

  const own = useMemo(() => items.filter((item) => item.type === type), [items, type]);
  const hasParts = useMemo(() => own.some(({ composite }) => composite), [own]);
  const columns = useMemo(() => {
    const names = new Set(["name", ...CATALOGUE[type].main_attributes, ...added]);
    const found = [...names].flatMap((name) => schema?.find((a) => a.name === name) ?? []);
    return hasParts ? [...found.slice(0, 1), COMPOSITE, ...found.slice(1)] : found;
  }, [schema, type, added, hasParts]);

  useTold("table", {
    type,
    filter: query,
    sort_by: sorting?.by ?? null,
    descending: sorting?.down ?? false,
    columns: added,
  });

  // Editing a value does not move its row. Only sorting again does.
  const names = own.map((item) => item.name).join("\n");
  const order = useMemo(() => {
    const column = columns.find((c) => c.name === sorting?.by);
    const sorted = column
      ? own.toSorted((a, b) => compare(valueOf(a, column), valueOf(b, column)))
      : own;
    return (sorting?.down ? sorted.toReversed() : sorted).map((item) => item.name);
  }, [names, sorting, columns.length]);
  const byName = useMemo(() => new Map(own.map((item) => [item.name, item])), [own]);
  const rows = useMemo(() => {
    const found = order.flatMap((name) => byName.get(name) ?? []);
    return found.filter((item) => matches(item, query));
  }, [order, byName, query]);
  const chosen = useMemo(
    () => new Set(selection.filter((ref) => ref.type === type).map((ref) => ref.name)),
    [selection, type],
  );

  const proposed = useProposed(type, query);
  if (!schema) return null;
  const others = schema.filter((a) => !columns.includes(a));
  return (
    <>
      <BulkBar
        key={columns.length}
        type={type}
        columns={columns.slice(1).filter((column) => column !== COMPOSITE)}
        rows={rows}
        chosen={rows.filter((row) => chosen.has(row.name))}
        isFiltered={query !== ""}
        note={note}
        onNote={setNote}
      >
        <select
          data-agent="show_table.columns"
          aria-label="Add a column"
          value=""
          onChange={(e) =>
            setAdded([...added, ...(e.target.value === ALL ? others.map(({ name }) => name) : [e.target.value])])
          }
        >
          <option value="">Add a column …</option>
          {others.length > 1 && <option value={ALL}>All {others.length} others</option>}
          {others.map((a) => (
            <option key={a.name} value={a.name}>
              {inWords(a)}
            </option>
          ))}
        </select>
      </BulkBar>
      <Grid
        type={type}
        columns={columns}
        rows={rows}
        chosen={chosen}
        isFiltered={query !== ""}
        proposed={proposed}
        sorting={sorting}
        onNote={setNote}
        onSort={(by) =>
          setSorting(sorting?.by !== by ? { by, down: false } : sorting.down ? null : { by, down: true })
        }
      />
    </>
  );
}

/** What the agent proposes for one component. */
interface Proposed {
  kind: Kind;
  values: Map<string, ValueChange>;
}

/** What the agent proposes for one type, in the scenario that is shown. */
function useProposed(type: ComponentType, query: string) {
  const preview = useStore((s) => s.preview);
  const scenario = useStore((s) => s.session!.parts.scenario);
  return useMemo(() => {
    const changes = new Map<string, Proposed>();
    for (const change of preview?.changes ?? []) {
      if (change.type !== type) continue;
      const values = change.values.filter((value) => value.scenario === null || value.scenario === scenario);
      changes.set(change.name, { kind: change.kind, values: new Map(values.map((value) => [value.attribute, value])) });
    }
    const isNew = (item: Item) => item.type === type && changes.get(item.name)?.kind === "added" && matches(item, query);
    return { changes, added: (preview?.items ?? []).filter(isNew) };
  }, [preview, type, scenario, query]);
}

interface GridProps {
  type: ComponentType;
  columns: Attribute[];
  rows: Item[];
  chosen: Set<string>;
  isFiltered: boolean;
  proposed: ReturnType<typeof useProposed>;
  sorting: Sorting | null;
  onSort: (by: string) => void;
  onNote: (note: string) => void;
}

function Grid({ type, columns, rows, chosen, isFiltered, proposed, sorting, onSort, onNote }: GridProps) {
  const scenario = useStore((s) => s.session!.parts.scenario);
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ top: 0, height: 600 });
  /** The row with the cursor stays in the page, also when it is out of sight. */
  const [active, setActive] = useState<number | null>(null);
  const buses = useStore((s) => s.items).filter((item) => item.type === "Bus");
  const carriers = useStore((s) => s.items).filter((item) => item.type === "Carrier");

  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) =>
      setView((old) => ({ ...old, height: entry!.contentRect.height })),
    );
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  /** The row from which Shift+click selects a range. */
  const anchor = useRef<string | null>(null);
  const pickRow = (index: number, event: MouseEvent) => {
    const add = event.ctrlKey || event.metaKey;
    const start = event.shiftKey ? rows.findIndex((row) => row.name === anchor.current) : -1;
    if (start >= 0) {
      const range = rows.slice(Math.min(start, index), Math.max(start, index) + 1);
      return choose({ components: range, mode: add ? "add" : "replace" });
    }
    anchor.current = rows[index]!.name;
    select([rows[index]!], add);
  };

  const only = chosen.size === 1 ? [...chosen][0] : null;
  useEffect(() => {
    const index = rows.findIndex((row) => row.name === only);
    if (index < 0 || !box.current || box.current.contains(document.activeElement)) return;
    const { scrollTop, clientHeight } = box.current;
    if (index * ROW < scrollTop || (index + 2) * ROW > scrollTop + clientHeight)
      box.current.scrollTop = index * ROW - clientHeight / 2;
  }, [only]);

  const first = Math.max(0, Math.floor(view.top / ROW) - SPARE);
  const last = Math.min(rows.length, Math.ceil((view.top + view.height) / ROW) + SPARE);
  const shown = Array.from({ length: Math.max(0, last - first) }, (_, i) => first + i);
  if (active !== null && active < rows.length && !shown.includes(active)) shown.push(active);

  /** Write a block of texts to the right and down from a cell. */
  const write = async (row: number, column: number, block: string[][]): Promise<boolean> => {
    let replaced = 0;
    const components = block.flatMap((texts, down) => {
      const item = rows[row + down];
      if (!item) return [];
      const cells = texts.flatMap((text, right) => {
        const attribute = columns[column + right];
        if (!attribute || attribute.name === "name" || attribute === COMPOSITE) return [];
        const value = toValue(text, attribute);
        const isSeries = item.series_attributes?.includes(attribute.name);
        if (value === undefined || (isSeries && text.trim() === "")) return [];
        if (!isSeries && value === valueOf(item, attribute)) return [];
        if (isSeries) replaced += 1;
        return [[attribute.name, value] as const];
      });
      return cells.length ? [{ type, name: item.name, values: Object.fromEntries(cells) }] : [];
    });
    if (components.length === 0) return true;
    const isDone = await act("update_components", { scenario: editedScenario(), components });
    if (isDone) onNote(replaced ? `Replaced ${replaced} time series by one value each.` : "");
    return isDone;
  };

  const goTo = (row: number, column: number) => {
    const index = Math.min(rows.length - 1, Math.max(0, row));
    // Draw the row now if it is out of sight. The next key may follow at once.
    flushSync(() => setActive(index));
    focusCell(index, column);
  };
  const focusCell = (index: number, column: number) => {
    const cell = box.current?.querySelector<HTMLInputElement>(`[data-cell="${index}/${column}"]`);
    cell?.focus();
    cell?.scrollIntoView({ block: "nearest", inline: "nearest" });
    if (cell?.type === "text") cell.select();
  };

  // Someone wants to edit this component, so go to its first number. A bus is easier to mistype.
  const edited = useEdited((s) => s.row);
  const [aim, setAim] = useState<{ index: number; column: number } | null>(null);
  useEffect(() => {
    // The filter goes away first, because it may hide the row.
    if (edited?.type !== type || isFiltered) return;
    const index = rows.findIndex(({ name }) => name === edited.name);
    // It may be new, and the page has not loaded it yet.
    if (edited.name !== null && index < 0) return;
    useEdited.setState({ row: null });
    if (rows.length === 0) return;
    setActive(Math.max(0, index));
    setAim({ index: Math.max(0, index), column: Math.max(1, columns.findIndex(({ kind }) => kind === "number")) });
  }, [edited, rows, isFiltered]);
  // By now, the row is in the page, also if it is out of sight.
  useEffect(() => {
    if (aim) focusCell(aim.index, aim.column);
  }, [aim]);

  const added = proposed.added.slice(0, MOST_ADDED);
  const width = PICK + 200 + (columns.length - 1) * 148;
  return (
    <div
      ref={box}
      className="grid-box"
      role="table"
      aria-label={CATALOGUE[type].plural}
      aria-rowcount={rows.length + 1}
      onScroll={(e) => setView({ ...view, top: e.currentTarget.scrollTop })}
    >
      <datalist id="table-buses">
        {buses.map(({ name }) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      <datalist id="table-carriers">
        {carriers.map(({ name }) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      <div className="grid-head" role="row" style={{ width }}>
        <span role="columnheader" className="pick" aria-label="Selected" />
        {columns.map(({ name, label, unit, description, kind }) => (
          <button
            data-agent="show_table.sort_by show_table.descending"
            key={name}
            role="columnheader"
            className={kind === "number" || kind === "integer" ? "number" : ""}
            aria-sort={sorting?.by !== name ? "none" : sorting.down ? "descending" : "ascending"}
            title={description}
            onClick={() => onSort(name)}
          >
            <AttributeName of={{ name, label, unit }} />
            {sorting?.by === name && (sorting.down ? <ArrowDown /> : <ArrowUp />)}
          </button>
        ))}
      </div>
      <div style={{ height: (rows.length + added.length) * ROW, width, position: "relative" }}>
        {shown.map((index) => {
          const item = rows[index]!;
          return (
            <div
              key={item.name}
              className="grid-row"
              role="row"
              aria-rowindex={index + 2}
              data-selected={chosen.has(item.name)}
              data-proposed={proposed.changes.get(item.name)?.kind}
              style={{ top: index * ROW }}
              data-agent="select"
              onMouseDownCapture={(e) => {
                // The cursor stays where it is.
                if (e.ctrlKey || e.metaKey) e.preventDefault();
              }}
              onClickCapture={(e) => {
                if (!(e.ctrlKey || e.metaKey) || (e.target as Element).closest(".pick")) return;
                e.preventDefault();
                e.stopPropagation();
                pickRow(index, e);
              }}
              onContextMenu={(e) => {
                // The values keep the menu of the browser, to copy and paste.
                if (!(e.target as Element).closest(".pick, [data-attribute=name]")) return;
                openMenu(e, [item], () => select([item]));
              }}
            >
              <span role="cell" className="pick">
              <button
                data-agent="select"
                aria-label={`Select ${item.name}`}
                aria-pressed={chosen.has(item.name)}
                title="Select this row. Ctrl or ⌘ adds it, Shift selects all up to it"
                onClick={(e) => pickRow(index, e)}
              >
                {chosen.has(item.name) ? <Check /> : <Sign of={proposed.changes.get(item.name)?.kind} />}
              </button>
              </span>
              {columns.map((attribute, column) => (
                <Cell
                  // What is typed belongs to one scenario.
                  key={`${scenario}/${attribute.name}`}
                  id={`${index}/${column}`}
                  item={item}
                  attribute={attribute}
                  proposed={proposed.changes.get(item.name)?.values.get(attribute.name)}
                  onFocus={() => setActive(index)}
                  onWrite={(block) => write(index, column, block)}
                  onMove={(down, right) => goTo(index + down, column + right)}
                />
              ))}
            </div>
          );
        })}
        {/* What is new comes last, so that no other row moves. It can be edited once it is applied. */}
        {added.map((item, index) => (
          <div key={`new ${item.name}`} className="grid-row" role="row" data-proposed="added" style={{ top: (rows.length + index) * ROW }}>
            <span role="cell" className="pick">
              <Sign of="added" />
            </span>
            {columns.map((attribute) => (
              <span role="cell" key={attribute.name} className={isNumeric(attribute) ? "number" : ""}>
                {item.series_attributes?.includes(attribute.name) ? "∿ over time" : shownValue(valueOf(item, attribute))}
              </span>
            ))}
          </div>
        ))}
      </div>
      {rows.length + added.length === 0 && (
        <p className="muted" role="status">
          {isFiltered ? "Nothing fits the filter. It looks for all words in the name, the carrier, the composite and the buses." : "Nothing to show."}
        </p>
      )}
    </div>
  );
}

/** What was typed, why it was not accepted, and what the network has instead. */
interface Refused {
  of: string;
  typed: string;
  problem: string;
  instead: string;
}

function refusedIn(network: number) {
  const found = recall<Map<string, Refused>>("refused", network) ?? new Map<string, Refused>();
  keep("refused", network, found);
  return found;
}

const isNumeric = ({ kind }: Attribute) => kind === "number" || kind === "integer";
const shownValue = (value: ReturnType<typeof valueOf>) => (value === null || value === "" ? "" : format(value));

const Sign = ({ of }: { of: Kind | undefined }) =>
  of ? (
    <b className="sign" title={`${of} by the agent, once you apply it`}>
      {SIGNS[of]}
    </b>
  ) : null;

/** The new value beside the one that counts until the user applies the proposal. */
const NewValue = ({ of }: { of: ValueChange | undefined }) =>
  of ? (
    <b className="new-value" title={`The agent proposes ${side(of, "after")} instead of ${side(of, "before")}`}>
      → {side(of, "after")}
    </b>
  ) : null;

function Cell(props: {
  id: string;
  item: Item;
  attribute: Attribute;
  proposed: ValueChange | undefined;
  onFocus: () => void;
  onWrite: (block: string[][]) => Promise<boolean>;
  onMove: (down: number, right: number) => void;
}) {
  const { id, item, attribute, proposed, onWrite, onMove } = props;
  const input = useRef<HTMLInputElement>(null);
  const value = valueOf(item, attribute);
  const text = value === null ? "" : String(value);
  const shown = useRef(text);
  /** Why the server has refused what is typed here. It stays, to correct it. */
  const network = useStore((s) => s.session!.network.id);
  const place = `${useStore((s) => s.session!.parts.scenario)} ${item.type} ${attribute.name} ${item.name}`;
  // Also while the row is out of sight, unless something else has changed the value since.
  const [refused] = useState(() => {
    const found = refusedIn(network).get(place);
    return found?.instead === text ? found : null;
  });
  const [problem, showProblem] = useState(refused?.problem ?? null);
  const setProblem = (next: string | null, typed = "") => {
    showProblem(next);
    const refused = refusedIn(network);
    if (next === null) refused.delete(place);
    else refused.set(place, { of: `${item.type} ${item.name}`, typed, problem: next, instead: text });
  };
  /** What is on its way, as the cell can be left again before the answer comes. */
  const saving = useRef<string | null>(null);
  const read = useStore((s) => s.itemsRead);
  // Here it is, or something else has replaced it.
  useEffect(() => void (saving.current = null), [item, read]);
  useEffect(() => {
    const field = input.current;
    // A change by the agent does not replace what the user is typing.
    const isTyping = field === document.activeElement && field?.value !== shown.current;
    const isRefused = problem !== null && text === shown.current;
    if (field && !isTyping && !isRefused) field.value = text;
    if (!isRefused) setProblem(null);
    shown.current = text;
    // Also for the same text: an undo may come before the page has seen the change.
  }, [text, item, read]);

  const onKeyDown = (event: KeyboardEvent) => {
    const field = input.current;
    if (event.key === "Escape" && field) {
      field.value = text;
      setProblem(null);
    }
    if (event.key === "F2") return field?.setSelectionRange(field.value.length, field.value.length);
    // The arrows also choose from a list of suggestions.
    const isArrow = event.key === "ArrowDown" || event.key === "ArrowUp";
    if (isArrow && field?.list) return;
    // Enter presses a button.
    if (event.key === "Enter" && !field) return;
    const down = { Enter: event.shiftKey ? -1 : 1, ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (down === undefined) return;
    event.preventDefault();
    if (event.key === "Enter" && event.altKey && attribute.time_series)
      return openSeries({ type: item.type, name: item.name, attribute: attribute.name });
    // Leaving the cell saves it.
    field?.blur();
    onMove(down, 0);
  };

  const label = `${attribute.name} of ${item.name}`;
  if (attribute === COMPOSITE)
    return (
      <span role="cell">
        {text && (
          <button
            data-agent="select.groups"
            className="link composite"
            data-cell={id}
            title={`Select all parts of ${text}`}
            aria-label={label}
            onKeyDown={onKeyDown}
            onClick={() => selectGroup("composite", text)}
          >
            {text}
          </button>
        )}
      </span>
    );
  if (item.series_attributes?.includes(attribute.name))
    return (
      <span role="cell">
        <button
          data-agent="show_time_series"
          className="link series"
          data-cell={id}
          aria-label={label}
          onKeyDown={onKeyDown}
          onClick={() =>
            openSeries({ type: item.type, name: item.name, attribute: attribute.name })
          }
        >
          ∿ over time
        </button>
        <NewValue of={proposed} />
      </span>
    );
  if (attribute.kind === "boolean")
    return (
      <span role="cell">
        <input
          data-agent="update_components"
          type="checkbox"
          data-cell={id}
          aria-label={label}
          checked={value === true}
          onFocus={props.onFocus}
          onKeyDown={onKeyDown}
          onChange={(e) => onWrite([[String(e.target.checked)]])}
        />
        <NewValue of={proposed} />
      </span>
    );

  const commit = async () => {
    const field = input.current!;
    if (field.value === text) return setProblem(null);
    const next = field.value.trim();
    const isSame =
      attribute.name === "name" ? next === text : toValue(next, attribute) === value;
    if (isSame) {
      field.value = text;
      return setProblem(null);
    }
    if (next === saving.current) return;
    saving.current = next;
    const isDone =
      attribute.name === "name" ? await rename(item, next) : await onWrite([[next]]);
    if (isDone) return setProblem(null);
    saving.current = null;
    setProblem(useStore.getState().error ?? "It was not accepted.", next);
  };
  const onPaste = (event: ClipboardEvent) => {
    const block = parseBlock(event.clipboardData.getData("text"));
    if (attribute.name === "name" || (block.length === 1 && block[0]!.length === 1)) return;
    event.preventDefault();
    void onWrite(block);
  };
  const isNumber = attribute.kind === "number" || attribute.kind === "integer";
  return (
    <span role="cell" data-attribute={attribute.name} data-proposed={proposed && "changed"}>
      <input
        data-agent="update_components"
        ref={input}
        type="text"
        data-cell={id}
        className={isNumber ? "number" : ""}
        aria-label={label}
        defaultValue={refused?.typed ?? text}
        aria-invalid={problem !== null}
        title={problem ? `Not saved, the network still has ${text || "nothing"} here. ${problem} Esc brings it back.` : undefined}
        data-usual={attribute.name !== "name" && value === attribute.default}
        list={
          isBusAttribute(attribute.name)
            ? "table-buses"
            : attribute.name === "carrier"
              ? "table-carriers"
              : undefined
        }
        onFocus={props.onFocus}
        // As in a spreadsheet: a click chooses the cell, so that typing replaces what is there.
        // Another click, a double-click or F2 puts the cursor into the text.
        onMouseDown={(event) => {
          const field = event.currentTarget;
          if (event.button !== 0 || event.shiftKey || event.ctrlKey || event.metaKey) return;
          if (event.detail === 1 && field === document.activeElement) return;
          event.preventDefault();
          field.focus();
          if (event.detail === 1) field.select();
          else field.setSelectionRange(field.value.length, field.value.length);
        }}
        onBlur={commit}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
      />
      {attribute.time_series && (
        <button
          data-agent="show_time_series"
          className="link series start"
          // Not on the way from cell to cell. The keys below open it from the cell.
          tabIndex={-1}
          aria-label={`${item.name}: ${attribute.name} over time`}
          title="Edit over time (Alt+Enter)"
          onClick={() => openSeries({ type: item.type, name: item.name, attribute: attribute.name })}
        >
          ∿
        </button>
      )}
      <NewValue of={proposed} />
    </span>
  );
}

async function rename({ type, name }: Item, next: string): Promise<boolean> {
  return act("update_components", { components: [{ type, name, new_name: next }] });
}
