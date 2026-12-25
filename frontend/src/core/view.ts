import { useEffect } from "react";

/** What this page shows, in the words of the actions of the agent, which reads it. */
const view: Record<string, unknown> = {};
let socket: WebSocket | null = null;
let timer = 0;

function send() {
  clearTimeout(timer);
  // Together, because one click often changes several things.
  timer = window.setTimeout(() => {
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ view }));
  }, 100);
}

/** Tell it through this connection from now on. */
export function tellThrough(next: WebSocket) {
  socket = next;
  send();
}

/** Tell the agent what a view shows, for as long as it is open. */
export function useTold(name: string, value: unknown) {
  useEffect(() => {
    view[name] = value;
    send();
    return () => {
      delete view[name];
      send();
    };
  }, [name, JSON.stringify(value)]);
}
