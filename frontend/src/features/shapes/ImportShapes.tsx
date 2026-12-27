import { useEffect, useRef, useState, type FormEvent } from "react";
import { callAction } from "../../core/api";
import { chooseDrawing } from "../../core/area";
import { useCommands } from "../../core/commands";
import { useStore } from "../../core/store";
import { chooseShapes, drawLayer, useShapeFile, useShapes, type OpenShapeFile } from "../../core/shapes";
import "../../ui/Dialog.css";
import { columnFor, INSIDE, nameOf, references, usualReference } from "./reference";

const close = () => useShapeFile.setState({ open: null });

/** A dialog that asks what the shapes of a file stand for, and imports them. */
export function ImportShapes() {
  const file = useShapeFile((s) => s.open);
  const network = useStore((s) => s.session!.network.id);
  // The agent can show another network, for which the matches are wrong.
  const open = file?.network === network ? file : null;
  const dialog = useRef<HTMLDialogElement>(null);
  // data-agent: import_shapes
  useCommands([
    { title: "Import shapes …", section: "Network", words: "geojson areas zones countries regions map", run: chooseShapes },
  ]);
  useEffect(() => {
    if (open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [open]);
  return (
    <dialog ref={dialog} className="form-dialog" aria-label="Import shapes" onClose={close}>
      {open && <ShapeForm file={open} />}
    </dialog>
  );
}

function ShapeForm({ file: { name, geojson, found } }: { file: OpenShapeFile }) {
  const layers = useShapes(false)?.found.layers ?? [];
  const [layer, setLayer] = useState(name);
  const [property, setProperty] = useState(found.suggested.name_property ?? "");
  const [reference, setReference] = useState(() => usualReference(found, property));
  /** What the user typed, or null while it follows the layer. */
  const [column, setColumn] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const isInside = reference === INSIDE;
  const usualColumn = columnFor(layer, found.references);
  const isTaken = found.references.includes((column ?? usualColumn).trim());
  useEffect(() => {
    // Esc would hide whether it worked.
    const dialog = form.current?.closest("dialog");
    if (!isBusy || !dialog) return;
    const stay = (event: Event) => event.preventDefault();
    // data-agent: caller
    dialog.addEventListener("cancel", stay);
    return () => dialog.removeEventListener("cancel", stay);
  }, [isBusy]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setIsBusy(true);
    try {
      const done = await callAction("import_shapes", {
        layer,
        geojson,
        name_property: property || null,
        refers_to: isInside ? (column ?? usualColumn).trim() : (nameOf(reference) ?? ""),
        place_buses: isInside,
      });
      if ("layer" in done) drawLayer(done.layer);
      chooseDrawing("map");
      close();
    } catch (error) {
      setFailure(error instanceof Error ? error.message : String(error));
      setIsBusy(false);
    }
  };

  return (
    <form ref={form} data-agent="import_shapes" onSubmit={submit}>
      <h2>Import shapes</h2>
      <p className="muted">
        {found.total.toLocaleString()} {found.total === 1 ? "shape" : "shapes"}
        {found.skipped > 0 && `, without ${found.skipped.toLocaleString()} that cannot be read`}
      </p>
      <label>
        Layer
        <input data-agent="import_shapes.layer" required value={layer} onChange={(e) => setLayer(e.target.value)} />
      </label>
      {layers.some((other) => other.name === layer.trim()) && <p>This replaces the layer that is there.</p>}
      {found.properties.length > 0 && (
        <label>
          Name of each shape
          <select
            data-agent="import_shapes.name_property"
            value={property}
            onChange={(e) => {
              setProperty(e.target.value);
              setReference(usualReference(found, e.target.value));
            }}
          >
            {found.properties.map(({ name, examples }) => (
              <option key={name} value={name}>
                {name}: {examples.join(", ")}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        Each stands for
        <select
          data-agent="import_shapes.refers_to import_shapes.place_buses"
          value={reference}
          onChange={(e) => setReference(e.target.value)}
        >
          {references(found, property).map(({ value, label }) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {isInside && (
        <label>
          Column of the buses
          <input
            data-agent="import_shapes.refers_to"
            required
            value={column ?? usualColumn}
            onChange={(e) => setColumn(e.target.value)}
          />
          <small className="muted">
            {isTaken
              ? "The buses have this column already. Those inside a shape lose what they have there."
              : "Each bus gets the name of its shape there, so you can also group and filter by it."}
          </small>
        </label>
      )}
      {failure && (
        <p className="failure" role="alert">
          {failure}
        </p>
      )}
      <div className="actions">
        <button className="primary" disabled={isBusy}>{isBusy ? "Importing …" : "Import"}</button>
        <button data-agent="step" type="button" disabled={isBusy} onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  );
}
