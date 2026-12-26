import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { useEffect, useRef, useState } from "react";
import { openSocket } from "../../core/api";
import { useFocusRequest } from "../../core/opened";
import "./terminal.css";

export default function TerminalPanel({ visible }: { visible: boolean }) {
  const container = useRef<HTMLDivElement>(null);
  const current = useRef<Terminal>(null);
  const [round, setRound] = useState(0);
  const [ended, setEnded] = useState(false);

  useEffect(() => {
    let active = true;
    const terminal = new Terminal({ fontSize: 13, cursorBlink: true, theme: { background: "#2a2320" } });
    current.current = terminal;
    const fit = new FitAddon();
    terminal.loadAddon(fit);
    terminal.open(container.current!);
    const socket = openSocket("/ws/terminal");
    socket.binaryType = "arraybuffer";
    const send = (message: object) => {
      if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
    };
    const refit = () => {
      if (container.current?.offsetParent) fit.fit();
    };
    terminal.onData((input) => send({ input }));
    terminal.onResize(({ rows, cols }) => send({ resize: [rows, cols] }));
    socket.onopen = () => {
      refit();
      send({ resize: [terminal.rows, terminal.cols] });
      terminal.focus();
    };
    socket.onmessage = (event) => terminal.write(new Uint8Array(event.data));
    socket.onclose = () => active && setEnded(true);
    const observer = new ResizeObserver(refit);
    observer.observe(container.current!);
    return () => {
      active = false;
      observer.disconnect();
      socket.close();
      terminal.dispose();
    };
  }, [round]);
  useFocusRequest(
    "terminal",
    () => {
      current.current?.focus();
      return true;
    },
    visible,
  );

  return (
    <div className="terminal" hidden={!visible}>
      <div ref={container} aria-label="Terminal" />
      {ended && (
        <button
          data-agent="shell"
          onClick={() => {
            setEnded(false);
            setRound(round + 1);
          }}
        >
          The terminal ended. Start again
        </button>
      )}
    </div>
  );
}
