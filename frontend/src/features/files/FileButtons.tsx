import { FilePlus2, FolderOpen, Save, SaveAll } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { callAction } from "../../core/api";
import { useCommands } from "../../core/commands";
import { withKeys } from "../../core/keys";
import { openPanel, useOpenRequest } from "../../core/opened";
import { withUnsaved } from "../../core/unsaved";
import { act, settled, showError, useStore } from "../../core/store";
import { NewNetwork } from "./NewNetwork";
import "./files.css";

/** Other parts of the page open the windows with `goTo`. */
export const FILES = { new: "new-network", open: "open-network" };

const TITLES = { new: "New network", open: "Open a network", save: "Save as" };

/** The networks whose unread runs the user knows of. */
const told = new Set<number>();

export function FileButtons() {
  const { network, workspace, downloads, save_problem } = useStore((s) => s.session)!;
  const runs = network.runs_to_save;
  const all = Object.entries(downloads);
  const [id, incoming] = all.find(([, { status }]) => status !== "failed") ?? all[0] ?? [];
  const dialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<"new" | "open" | "save">("open");
  const [opened, setOpened] = useState(0);
  const [files, setFiles] = useState<string[]>([]);

  // The file is written while one goes on working, so this comes later than the answer.
  useEffect(() => {
    if (save_problem) showError(`'${save_problem.path}' was not saved: ${save_problem.problem}`);
  }, [save_problem?.id]);

  useEffect(() => {
    if (!network.unread_runs || told.has(network.id)) return;
    told.add(network.id);
    showError(`The network opened without the runs in its file: ${network.unread_runs}`);
  }, [network.id]);

  const show = async (next: typeof mode) => {
    try {
      if (next === "open") setFiles(await callAction("list_files"));
      setMode(next);
      setOpened((count) => count + 1);
      dialog.current?.showModal();
    } catch (error) {
      showError(error);
    }
  };
  useOpenRequest((id) => id === FILES.new, () => show("new"));
  useOpenRequest((id) => id === FILES.open, () => show("open"));
  const run: typeof act = (name, ...args) => {
    dialog.current?.close();
    return act(name, ...args);
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const path = String(form.get("path"));
    // Without any runs, nobody was asked.
    const choice = runs > 0 ? { runs: form.has("runs") } : {};
    dialog.current?.close();
    withUnsaved("Save the network", () => run("save_network", { path: path.endsWith(".nc") ? path : `${path}.nc`, wait: false, ...choice }));
  };

  const save = async () => {
    if (!network.path) return show("save");
    withUnsaved("Save the network", async () => {
      // What was typed a moment ago belongs to the file. If it was refused, the user sees why.
      if (await settled()) await run("save_network", { wait: false });
    });
  };
  const saveWithKeys = async () => {
    // Fields take what is typed when the cursor leaves them, as it does for a click on a button.
    const field = document.activeElement;
    if (!(field instanceof HTMLElement)) return save();
    field.blur();
    await save();
    if (document.activeElement === document.body && !document.querySelector("dialog[open]")) field.focus();
  };
  // data-agent: new_network open_preset load_network save_network
  useCommands([
    { title: "New network …", section: "Network", words: "create example", run: () => show("new") },
    { title: "Open a preset …", section: "Network", words: "example download pypsa-eur pypsa-de published", run: () => show("new") },
    { title: "Open a network …", section: "Network", words: "file load", keys: ["Mod+O"], run: () => show("open") },
    { title: "Save", section: "Network", words: "file", keys: ["Mod+S"], run: saveWithKeys },
    { title: "Save as …", section: "Network", words: "file", keys: ["Mod+Shift+S"], run: () => show("save") },
  ]);

  return (
    <>
      <button data-agent="step" className="quiet" title="New network" onClick={() => show("new")}>
        <FilePlus2 /> New
      </button>
      {incoming && (
        <button data-agent="step" className="quiet incoming" title={incoming.problem ?? undefined} onClick={() => (id?.startsWith("data:") ? openPanel("data") : show("new"))}>
          {incoming.status === "failed" ? (
            <span className="warning">Download failed</span>
          ) : (
            <>
              <progress value={incoming.status === "opening" ? undefined : incoming.progress} aria-label={`Download of ${incoming.name}`} />
              {incoming.status === "opening" ? "Opening …" : `${Math.round(incoming.progress * 100)} %`}
            </>
          )}
        </button>
      )}
      <button data-agent="step" className="quiet" title={withKeys("Open", "Mod+O")} onClick={() => show("open")}>
        <FolderOpen /> Open
      </button>
      <button
        data-agent="save_network"
        className="quiet"
        title={withKeys("Save", "Mod+S")}
        onClick={save}
      >
        <Save /> {network.saving ? "Saving …" : "Save"}
      </button>
      <button data-agent="step" className="quiet" title={withKeys("Save as", "Mod+Shift+S")} onClick={() => show("save")}>
        <SaveAll /> Save as
      </button>

      <dialog ref={dialog} aria-label={TITLES[mode]} className={mode === "new" ? "new-network" : undefined}>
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
        ) : mode === "new" ? (
          <NewNetwork run={run} close={() => dialog.current?.close()} />
        ) : (
          <form key={opened} data-agent="save_network.path" onSubmit={submit}>
            <h2>Save as</h2>
            <label>
              File name
              <input name="path" required defaultValue={network.path ?? "network.nc"} />
            </label>
            {runs > 0 && (
              <label className="with-runs">
                <input data-agent="save_network.runs" name="runs" type="checkbox" defaultChecked={network.saves_runs} />
                <span>
                  With the results of {runs === 1 ? "the last run" : `the last ${runs} runs`}
                  <small className="muted">Each run makes the file larger.</small>
                </span>
              </label>
            )}
            <button className="primary">Save</button>
          </form>
        )}
        <button data-agent="step" onClick={() => dialog.current?.close()}>{mode === "new" ? "Close" : "Cancel"}</button>
      </dialog>
    </>
  );
}
