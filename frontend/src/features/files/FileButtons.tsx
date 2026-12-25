import { FilePlus2, FolderOpen, Save, SaveAll } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { callAction } from "../../core/api";
import { act, showError, useStore } from "../../core/store";
import "./files.css";

export function FileButtons() {
  const { network, workspace } = useStore((s) => s.session)!;
  const dialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<"new" | "open" | "save">("open");
  const [files, setFiles] = useState<string[]>([]);

  const show = async (next: typeof mode) => {
    try {
      if (next === "open") setFiles(await callAction("list_files"));
      setMode(next);
      dialog.current?.showModal();
    } catch (error) {
      showError(error);
    }
  };
  const run: typeof act = (name, ...args) => {
    dialog.current?.close();
    return act(name, ...args);
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (mode === "save") {
      const path = String(data.get("path"));
      void run("save_network", { path: path.endsWith(".nc") ? path : `${path}.nc` });
    } else void run("new_network", { template: "empty", hours: Number(data.get("hours")) });
  };

  return (
    <>
      <button data-agent="step" className="quiet" onClick={() => show("new")}>
        <FilePlus2 /> New
      </button>
      <button data-agent="step" className="quiet" onClick={() => show("open")}>
        <FolderOpen /> Open
      </button>
      <button
        data-agent="save_network"
        className="quiet"
        onClick={() => (network.path ? run("save_network") : show("save"))}
      >
        <Save /> Save
      </button>
      <button data-agent="step" className="quiet" onClick={() => show("save")}>
        <SaveAll /> Save as
      </button>

      <dialog ref={dialog}>
        {mode === "open" ? (
          <>
            <h2>Open a network</h2>
            <p className="muted">Folder: {workspace}</p>
            {files.length === 0 && <p>There are no .nc files in this folder.</p>}
            <ul className="files">
              {files.map((path) => (
                <li key={path}>
                  <button data-agent="load_network" onClick={() => run("load_network", { path })}>{path}</button>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <form data-agent="save_network.path new_network.hours" onSubmit={submit} key={mode}>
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
                <button data-agent="new_network.template" type="button" onClick={() => run("new_network", { template: "example" })}>
                  Open the example instead
                </button>
              </>
            )}
            <button className="primary">{mode === "save" ? "Save" : "Create"}</button>
          </form>
        )}
        <button data-agent="step" onClick={() => dialog.current?.close()}>Cancel</button>
      </dialog>
    </>
  );
}
