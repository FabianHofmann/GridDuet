import { create } from "zustand";
import { callAction, openSocket, type ActionName, type Arguments } from "./api";
import type { Attribute, ComponentType, Item, Ref, ResultTables, SessionState } from "./generated";

const EVERYTHING = 1_000_000;

interface Store {
  connected: boolean;
  session: SessionState | null;
  items: Item[];
  itemsOf: string;
  results: ResultTables | null;
  schemas: Partial<Record<ComponentType, Attribute[]>>;
  draft: ComponentType | null;
  error: string | null;
}

export const useStore = create<Store>(() => ({
  connected: false,
  session: null,
  items: [],
  itemsOf: "",
  results: null,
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

export function select(ref: Ref | null, add = false) {
  const current = get().session?.selection ?? [];
  const target = ref && { type: ref.type, name: ref.name };
  let components = target ? [target] : [];
  if (target && add) {
    const others = current.filter((other) => !sameRef(other, target));
    components = others.length < current.length ? others : [...current, target];
  }
  set({ draft: null });
  if (components.length || current.length) void act("select", { components });
}

export async function loadSchema(type: ComponentType) {
  if (get().schemas[type]) return;
  try {
    const schema = await callAction("describe_type", { type });
    set((s) => ({ schemas: { ...s.schemas, [type]: schema } }));
  } catch (error) {
    showError(error);
  }
}

const resultsKey = (s: SessionState | null) =>
  s?.results ? `${s.optimization?.id}/${s.state_id}/${JSON.stringify(s.results)}` : "";

async function receive(session: SessionState) {
  const previous = get().session;
  set({ session });
  const isCurrent = () => get().session?.state_id === session.state_id;
  try {
    if (previous?.state_id !== session.state_id) {
      const { items } = await callAction("get_components", {
        limit: EVERYTHING,
      });
      if (isCurrent()) set({ items, itemsOf: `${session.network.path} ${session.network.name}` });
    }
    if (resultsKey(previous) !== resultsKey(session)) {
      const results = session.results
        ? await callAction("get_results", { limit: EVERYTHING })
        : null;
      if (isCurrent()) set({ results: results && "lines" in results ? results : null });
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
    socket.onopen = () => set({ connected: true, session: null });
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

/** The highest loading of each line in the last results, by name. */
export const loadingByName = (results: ResultTables | null) =>
  new Map(results?.lines.map((line) => [line.name, line.max_loading]));
