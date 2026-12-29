import { create } from "zustand";
import { callAction, callWith, openSocket, type ActionName, type Arguments } from "./api";
import { refKey } from "./catalogue";
import type { Draft } from "./draft";
import type {
  Actions,
  Attribute,
  ComponentType,
  Item,
  Preview,
  Ref,
  ResultTables,
  SessionState,
  SnapshotState,
} from "./generated";
import { reuse } from "./reuse";
import { tellThrough } from "./view";

export const EVERYTHING = 1_000_000;

interface Store {
  connected: boolean;
  session: SessionState | null;
  items: Item[];
  /** The id of the network that `items` belong to. */
  itemsOf: number | null;
  /** The inputs that `items` show, see `inputsVersion`. */
  itemsVersion: string | null;
  /** Rises each time they were read. An item stays the same object if nothing in it is new. */
  itemsRead: number;
  results: ResultTables | null;
  /** Changes with each run and each opened network. */
  resultsId: number | null;
  /** What the agent proposes to change. */
  preview: Preview | null;
  /** The snapshot that the views show, or null for the whole period. */
  moment: SnapshotState | null;
  schemas: Partial<Record<ComponentType, Attribute[]>>;
  draft: Draft | null;
  error: string | null;
}

export const useStore = create<Store>(() => ({
  connected: false,
  session: null,
  items: [],
  itemsOf: null,
  itemsVersion: null,
  itemsRead: 0,
  results: null,
  resultsId: null,
  preview: null,
  moment: null,
  schemas: {},
  draft: null,
  error: null,
}));

const { getState: get, setState: set } = useStore;

/** Tells errors with the same text apart. */
let errors = 0;

export function showError(error: unknown) {
  errors += 1;
  set({ error: error instanceof Error ? error.message : String(error) });
}

const running = new Set<Promise<boolean>>();

/** Do an action, and show the error if it fails. */
export const act = <N extends ActionName>(name: N, ...args: Arguments<N>): Promise<boolean> =>
  attempt(() => callAction(name, ...args));

/** Do a call as `act` does, for one whose answer matters. */
export function attempt(work: () => Promise<unknown>): Promise<boolean> {
  const before = errors;
  const done = work().then(
    () => {
      // An error that came meanwhile is about something else, and has to be read.
      if (errors === before) set({ error: null });
      return true;
    },
    (error) => {
      showError(error);
      return false;
    },
  );
  running.add(done);
  return done.finally(() => running.delete(done));
}

/** Wait for the actions that the server has not answered yet. False if one of them fails. */
export const settled = async () => (await Promise.all(running)).every(Boolean);

export const sameRef = (a: Ref, b: Ref) => a.type === b.type && a.name === b.name;

type Choice = Omit<Actions["select"]["arguments"], "keep_charts">;

/** Clicks that the server has not answered yet, one after the other. */
let choosing: Promise<Ref[] | null> = Promise.resolve(null);
let waiting = 0;
/** The last answer, and what the page knew when it came. */
let answered: { selection: Ref[]; known: SessionState | null } | null = null;

/** Whether the page knows what the last click has selected. The news can come after the answer. */
function isUpToDate(session: SessionState): boolean {
  if (waiting > 0) return false;
  if (answered === null || answered.known !== session) return true;
  return JSON.stringify(answered.selection) === JSON.stringify(session.selection);
}

/**
 * Select components, groups and composites, or change what is selected. The server knows
 * what belongs to a group, so it works out the rest. The statistics then show only that.
 */
export function choose(choice: Choice) {
  const { components = [], groups = [], mode = "replace" } = choice;
  const singles = (components ?? []).map(({ type, name }) => ({ type, name }));
  const isEmpty = singles.length === 0 && (groups ?? []).length === 0;
  if (isEmpty && mode !== "replace") return;
  set({ draft: null });
  const before = get().session;
  const isNothing = !before?.selection.length && !before?.selected_groups.length && !before?.charted;
  if (isEmpty && isNothing && waiting === 0) return;
  enqueue(async () => ({ components: singles, groups, mode}));
}

/** Whether this, and nothing else, was picked. A composite can also have been by its `parts`. */
function isAll({ components, groups }: Choice, parts: Ref[]): boolean {
  const { session, draft } = get();
  // What was picked in a chart does not count for the statistics yet, but a click makes it.
  if (!session || session.charted || draft || !isUpToDate(session)) return false;
  const { selected_components: singles, selected_groups: labels } = session;
  const isEach = parts.length > 0 && labels.length === 0 && singles.length === parts.length;
  if (isEach && singles.every((one) => parts.some((part) => sameRef(one, part)))) return true;
  return (
    singles.length === (components ?? []).length &&
    labels.length === (groups ?? []).length &&
    singles.every((one) => components!.some((ref) => sameRef(one, ref))) &&
    labels.every((one) => groups!.some(({ group, label }) => one.group === group && one.label === label))
  );
}

/**
 * A click on an entry of a list selects only that, and another click selects nothing.
 * With Ctrl or ⌘, it adds the entry to the selection, or takes it out.
 */
export function chooseListed(
  choice: Choice,
  click: { ctrlKey: boolean; metaKey: boolean; detail: number },
  parts: Ref[] = [],
) {
  if (click.ctrlKey || click.metaKey) return choose({ ...choice, mode: "toggle" });
  // The second half of a double-click shall not undo the first.
  if (click.detail > 1) return;
  choose(isAll(choice, parts) ? {} : choice);
}

/** One after the other, because each click builds on the one before. */
function enqueue(
  find: () => Promise<Actions["select"]["arguments"] | null>,
  onDone?: (selection: Ref[]) => void,
) {
  const isFirst = waiting === 0;
  const before = errors;
  waiting += 1;
  const previous = choosing;
  choosing = callWith("select", find)
    .then((answer) => {
      if (answer === null) return isFirst ? null : previous;
      const { selection } = answer;
      answered = { selection, known: get().session };
      if (errors === before) set({ error: null });
      onDone?.(selection);
      return selection;
    })
    .catch((error) => {
      showError(error);
      return null;
    })
    .finally(() => (waiting -= 1));
}

/**
 * Select what is behind a mark of a chart, which stays as it is. Nothing is behind it if
 * the chart still catches up with another selection, which such a click must not clear.
 */
export function chooseInChart(find: () => Promise<Ref[]>, add: boolean, onDone: (selection: Ref[]) => void) {
  set({ draft: null });
  enqueue(async () => {
    const components = await find();
    if (components.length === 0) return null;
    return { components, mode: add ? "toggle" : "replace", keep_charts: true };
  }, onDone);
}

/** Whether a click still waits for the server, so that the selection is about to change. */
export const isChoosing = () => waiting > 0;

/** Delete what is selected, also if the page does not know yet what that is. */
export async function deleteSelected() {
  const selecting = waiting > 0 ? choosing : null;
  const known = get().session?.selection ?? [];
  if (!selecting && known.length === 0) return;
  await attempt(() =>
    // It takes its place now, so that it is about the network that is shown now.
    callWith("delete_components", async () => {
      const components = (await selecting) ?? known;
      return components.length > 0 ? { components } : null;
    }),
  );
}

/** Select components. With `add`, add them to the selection, or remove them from it. */
export const select = (components: Ref[], add = false) =>
  choose({ components, mode: add ? "toggle" : "replace" });

/** The attributes can change with the network: a link with three buses adds some. */
export async function loadSchema(type: ComponentType) {
  try {
    const schema = await callAction("describe_type", { type });
    set((s) => ({ schemas: { ...s.schemas, [type]: schema } }));
  } catch (error) {
    showError(error);
  }
}

async function loadPreview(version: number | null) {
  const preview = version === null ? null : await callAction("get_proposal", { limit: EVERYTHING });
  if ((get().session?.proposal?.version ?? null) === version) set({ preview });
}

/** False while the page still reads the results of a new run. */
export const useResultsReady = () =>
  useStore((s) => s.results !== null && s.resultsId === s.session?.results?.id);

const resultsKey = (s: SessionState | null) =>
  // What the statistics compare changes no result.
  s?.results ? `${s.state_id}/${JSON.stringify({ ...s.results, cases: null })}` : "";

/** Changes when the inputs that the views show may have changed. */
export const inputsVersion = (session: SessionState) =>
  `${session.state_id}/${session.parts.scenario}`;

/** The chosen moment in other results, or null if they have none at this time. */
async function sameMoment(moment: SnapshotState | null, { results }: SessionState) {
  if (!moment || !results || moment.index >= results.snapshots.count) return null;
  try {
    const found = await callAction("get_snapshot", { index: moment.index, limit: EVERYTHING });
    return "branches" in found && found.snapshot === moment.snapshot ? found : null;
  } catch {
    // The results may have changed again meanwhile.
    return null;
  }
}

async function receive(session: SessionState) {
  const previous = get().session;
  set({ session });
  if (previous && previous.network.id !== session.network.id) set({ draft: null });
  const inputs = inputsVersion(session);
  const isCurrent = () => {
    const now = get().session;
    return now !== null && inputsVersion(now) === inputs;
  };
  const isNew = previous === null || inputsVersion(previous) !== inputs;
  try {
    if (isNew) {
      const { items } = await callAction("get_components", {
        limit: EVERYTHING,
      });
      if (isCurrent())
        set((s) => ({
          // Another network is always new, also a copy with the same components.
          items: s.itemsOf === session.network.id ? reuse(s.items, items, refKey) : items,
          itemsOf: session.network.id,
          itemsVersion: inputs,
          itemsRead: s.itemsRead + 1,
        }));
    }
    const version = session.proposal?.version ?? null;
    if (version !== (previous?.proposal?.version ?? null) || (isNew && version !== null)) await loadPreview(version);
    if (resultsKey(previous) !== resultsKey(session)) {
      const results = session.results
        ? await callAction("get_results", { limit: EVERYTHING })
        : null;
      const id = session.results?.id ?? null;
      const { moment, resultsId } = get();
      const kept = id === resultsId ? moment : await sameMoment(moment, session);
      if (!isCurrent()) return;
      set({
        results: results && "tables" in results ? results : null,
        resultsId: id,
        // An edit makes results outdated, but the chosen moment stays. After a new run or in
        // another network, it does if there is one at the same time.
        moment: id === resultsId ? get().moment : kept,
      });
    }
  } catch (error) {
    showError(error);
  }
}

export function connect(): () => void {
  let stopped = false;
  let retry = 0;
  let socket: WebSocket;
  const open = () => {
    socket = openSocket("/ws/events");
    socket.onopen = () => {
      set({ connected: true, session: null, preview: null });
      tellThrough(socket);
    };
    socket.onmessage = (event) => void receive(JSON.parse(event.data));
    socket.onclose = () => {
      if (stopped) return;
      set({ connected: false });
      retry = window.setTimeout(open, 1000);
    };
  };
  open();
  return () => {
    stopped = true;
    clearTimeout(retry);
    socket.close();
  };
}
