import { create } from "zustand";
import { callAction, openSocket, type ActionName, type Arguments } from "./api";
import type { Draft } from "./draft";
import type {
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

export async function act<N extends ActionName>(
  name: N,
  ...args: Arguments<N>
): Promise<boolean> {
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

/**
 * Select components. With `add`, add them to the selection, or remove them from it. With
 * `keepCharts`, the statistics keep what they show. Else they show only the selection.
 */
export function select(refs: Ref[], add = false, keepCharts = false) {
  const before = get().session;
  const current = before?.selection ?? [];
  const targets = refs.map(({ type, name }) => ({ type, name }));
  let components = targets;
  if (add) {
    const others = current.filter((other) => !targets.some((ref) => sameRef(ref, other)));
    const allSelected = others.length === current.length - targets.length;
    components = allSelected ? others : [...others, ...targets];
  }
  set({ draft: null });
  const isNothingNew = components.length === 0 && current.length === 0;
  if (isNothingNew && !before?.selected_group && !before?.charted) return;
  // At once, because the next click may build on it before the server answers.
  set(({ session }) => {
    if (!session) return {};
    const { selection, selected_group } = session;
    const charted = keepCharts ? (session.charted ?? { selection, selected_group }) : null;
    return { session: { ...session, selection: components, selected_group: null, charted } };
  });
  void act("select", { components, keep_charts: keepCharts });
}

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
