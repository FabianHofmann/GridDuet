import { READ_ONLY, type Actions } from "./generated";
import { inOrder } from "./order";

const STORAGE_KEY = "gridduet-token";

function readToken(): string {
  const given = new URLSearchParams(location.hash.slice(1)).get("token");
  if (given) {
    sessionStorage.setItem(STORAGE_KEY, given);
    history.replaceState(null, "", location.pathname);
  }
  return given ?? sessionStorage.getItem(STORAGE_KEY) ?? "";
}

const token = readToken();
export const hasToken = token !== "";

/** Where a page keeps something for when it is loaded again. Another start of the app has other networks. */
export const storageKey = (name: string) => `gridduet-${name}-${token}`;

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify(body),
  });
  const text = await response.text();
  if (response.ok) return JSON.parse(text) as T;
  let message = text;
  try {
    message = String(JSON.parse(text).detail);
  } catch {
    message ||= `Error ${response.status}`;
  }
  throw new Error(message);
}

export type ActionName = keyof Actions;
/** The arguments of an action. Leave them out if none is required. */
export type Arguments<N extends ActionName> = object extends Actions[N]["arguments"]
  ? [args?: Actions[N]["arguments"]]
  : [args: Actions[N]["arguments"]];

/**
 * The server answers requests at the same time, so a click could overtake what was typed just
 * before, which would then change the network that the click has shown. So whatever changes
 * something waits for what was sent before it. Reading does not wait.
 */
const change = inOrder();

const send = <N extends ActionName>(name: N, args?: Actions[N]["arguments"]) =>
  post<Actions[N]["result"]>(`/api/actions/${name}`, args ?? {});

export const callAction = <N extends ActionName>(name: N, ...[args]: Arguments<N>) =>
  READ_ONLY.has(name) ? send(name, args) : change(() => send(name, args));

/**
 * Like `callAction`, for arguments that have to be found first. It keeps its place among the
 * changes meanwhile. `find` may only read, or it would wait for itself. With null, nothing is sent.
 */
export const callWith = <N extends ActionName>(name: N, find: () => Promise<Actions[N]["arguments"] | null>) =>
  change(async () => {
    const args = await find();
    return args === null ? null : send(name, args);
  });

export const decide = (id: string, approve: boolean) =>
  change(() => post<unknown>(`/api/confirmations/${id}`, { approve }));

export const openSocket = (path: string) =>
  new WebSocket(`ws://${location.host}${path}`, ["gridduet", token]);
