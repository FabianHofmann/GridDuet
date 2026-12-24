import { useRef, useState, type FormEvent } from "react";
import { callAction } from "./api";
import { act, showError, useStore } from "./store";

export function TopBar() {
  const session = useStore((s) => s.session)!;
  const { network, optimization, next_undo } = session;
  const dialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<"new" | "open" | "save">("open");
  const [files, setFiles] = useState<string[]>([]);
  const running = optimization?.status === "running";

  const show = async (next: typeof mode) => {
    try {
      if (next === "open") setFiles(await callAction<string[]>("list_files"));
      setMode(next);
      dialog.current?.showModal();
    } catch (error) {
      showError(error);
    }
  };
  const run = (name: string, args: object = {}) => {
    dialog.current?.close();
    void act(name, args);
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (mode === "save") {
      const path = String(data.get("path"));
      run("save_network", { path: path.endsWith(".nc") ? path : `${path}.nc` });
    } else run("new_network", { template: "empty", hours: Number(data.get("hours")) });
  };

  return (
    <header>
      <strong>{network.name || "Unnamed network"}</strong>
      <span className="muted">
        {network.path ?? "no file"}
        {network.unsaved_changes && " · unsaved changes"}
      </span>
      <span className="spacer" />
      <button onClick={() => show("new")}>New</button>
      <button onClick={() => show("open")}>Open</button>
      <button onClick={() => (network.path ? run("save_network") : show("save"))}>Save</button>
      <button onClick={() => show("save")}>Save as</button>
      <button disabled={!next_undo} title={next_undo ?? ""} onClick={() => run("undo")}>
        Undo
      </button>
      <button className="primary" disabled={running} onClick={() => run("optimize")}>
        {running ? "Optimizing …" : "Optimize"}
      </button>

      <dialog ref={dialog}>
        {mode === "open" ? (
          <>
            <h2>Open a network</h2>
            <p className="muted">Folder: {session.workspace}</p>
            {files.length === 0 && <p>There are no .nc files in this folder.</p>}
            <ul className="files">
              {files.map((path) => (
                <li key={path}>
                  <button onClick={() => run("load_network", { path })}>{path}</button>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <form onSubmit={submit} key={mode}>
            {mode === "save" ? (
              <>
                <h2>Save as</h2>
                <label>
                  File name
                  <input name="path" required defaultValue={network.path ?? "network.nc"} />
                </label>
              </>
            ) : (
              <>
                <h2>New network</h2>
                <label>
                  Hours
                  <input name="hours" type="number" min={1} max={8784} defaultValue={24} />
                </label>
                <button type="button" onClick={() => run("new_network", { template: "example" })}>
                  Open the example instead
                </button>
              </>
            )}
            <button className="primary">{mode === "save" ? "Save" : "Create"}</button>
          </form>
        )}
        <button onClick={() => dialog.current?.close()}>Cancel</button>
      </dialog>
    </header>
  );
}
