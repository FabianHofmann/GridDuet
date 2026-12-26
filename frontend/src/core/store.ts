import { create } from "zustand";
import { callAction, openSocket, type ActionName, type Arguments } from "./api";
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
  results: null,
  resultsId: null,
  preview: null,
  moment: null,
  schemas: {},
  draft: null,
  error: null,
}));

const { getState: get, setState: set } = useStore;

export const showError = (error: unknown) =>
  set({ error: error instanceof Error ? error.message : String(error) });

const running = new Set<Promise<boolean>>();

/** Do an action, and show the error if it fails. */
export function act<N extends ActionName>(name: N, ...args: Arguments<N>): Promise<boolean> {
  const done = tryTo(name, ...args);
  running.add(done);
  return done.finally(() => running.delete(done));
}

/** Wait for the actions that the server has not answered yet. False if one of them fails. */
export const settled = async () => (await Promise.all(running)).every(Boolean);

async function tryTo<N extends ActionName>(name: N, ...args: Arguments<N>): Promise<boolean> {
  try {
    await callAction(name, ...args);
    set({ error: null });
    return true;
  } catch (error) {
    showError(error);
    return false;
  }
}

export const sameRef = (a: Ref, b: Ref) => a.type === b.type && a.name === b.name;

type Choice = Omit<Actions["select"]["arguments"], "keep_charts">;

/** Clicks that the server has not answered yet, one after the other. */
let choosing: Promise<Ref[] | null> = Promise.resolve(null);
let waiting = 0;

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

/** One after the other, because each click builds on the one before. */
function enqueue(find: () => Promise<Actions["select"]["arguments"] | null>) {
  const isFirst = waiting === 0;
  waiting += 1;
  choosing = choosing
    .then(async (before) => {
      const wanted = await find();
      if (wanted === null) return isFirst ? null : before;
      const { selection } = await callAction("select", wanted);
      set({ error: null });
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
export function chooseInChart(find: () => Promise<Ref[]>, add: boolean) {
  set({ draft: null });
  enqueue(async () => {
    const components = await find();
    if (components.length === 0) return null;
    return { components, mode: add ? "toggle" : "replace", keep_charts: true };
  });
}

/** Delete what is selected, also if the page does not know yet what that is. */
export async function deleteSelected() {
  const known = waiting > 0 ? await choosing : null;
  const components = known ?? get().session?.selection ?? [];
  if (components.length > 0) await act("delete_components", { components });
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
  s?.results ? `${s.state_id}/${JSON.stringify(s.results)}` : "";

/** Changes when the inputs that the views show may have changed. */
export const inputsVersion = (session: SessionState) =>
  `${session.state_id}/${session.parts.scenario}`;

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
      if (isCurrent()) set({ items, itemsOf: session.network.id, itemsVersion: inputs });
    }
    const version = session.proposal?.version ?? null;
    if (version !== (previous?.proposal?.version ?? null) || (isNew && version !== null)) await loadPreview(version);
    if (resultsKey(previous) !== resultsKey(session)) {
      const results = session.results
        ? await callAction("get_results", { limit: EVERYTHING })
        : null;
      if (!isCurrent()) return;
      const id = session.results?.id ?? null;
      set({
        results: results && "tables" in results ? results : null,
        resultsId: id,
        // An edit makes results outdated, but the chosen moment stays. A new run ends it.
        moment: id === get().resultsId ? get().moment : null,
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
