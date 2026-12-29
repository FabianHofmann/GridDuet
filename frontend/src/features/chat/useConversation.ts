import { useEffect, useRef, useState } from "react";
import { openSocket } from "../../core/api";
import type { ChatUpdate } from "../../core/generated";
import { merge, type Conversation } from "./conversation";

/** The conversation lives in the server, so it survives a reload of the page. */
export function useConversation() {
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const socket = useRef<WebSocket>(null);
  useEffect(() => {
    let stopped = false;
    let retry = 0;
    const open = () => {
      const current = openSocket("/ws/chat");
      socket.current = current;
      let isFirst = true;
      current.onmessage = (event) => {
        const update = JSON.parse(event.data) as ChatUpdate;
        const isWhole = isFirst;
        isFirst = false;
        setConversation((old) => merge(isWhole ? null : old, update));
      };
      current.onclose = () => {
        if (stopped) return;
        setConversation((old) => old && { ...old, connected: false });
        retry = window.setTimeout(open, 1000);
      };
    };
    open();
    return () => {
      stopped = true;
      clearTimeout(retry);
      socket.current?.close();
    };
  }, []);
  const tell = (message: { send: string } | { stop: true } | { retry: true } | { restart: true }) =>
    socket.current?.send(JSON.stringify(message));
  return { conversation, tell };
}
