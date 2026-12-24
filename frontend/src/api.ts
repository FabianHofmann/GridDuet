const STORAGE_KEY = "pypsa-gui-token";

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

export const callAction = <T>(name: string, args: object = {}) =>
  post<T>(`/api/actions/${name}`, args);

export const decide = (id: string, approve: boolean) =>
  post<unknown>(`/api/confirmations/${id}`, { approve });

export const openSocket = (path: string) =>
  new WebSocket(`ws://${location.host}${path}`, ["pypsa-gui", token]);
