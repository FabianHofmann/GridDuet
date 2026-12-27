import { useEffect, useRef, useState, type FormEvent } from "react";
import { callAction } from "../../core/api";
import { chooseDrawing } from "../../core/area";
import { useCommands } from "../../core/commands";
import type { Shapes } from "../../core/generated";
import { useGroups } from "../../core/groups";
import { createAreas, drawLayer, useNewAreas } from "../../core/shapes";
import { useStore } from "../../core/store";
import "../../ui/Dialog.css";
import { useStayOpen } from "./useStayOpen";

const close = () => useNewAreas.setState({ network: null });

/** A dialog that creates areas around the buses, where each point belongs to the nearest one. */
export function CreateAreas() {
  const network = useStore((s) => s.session!.network.id);
  // The agent can show another network, which has other columns.
  const isOpen = useNewAreas((s) => s.network) === network;
  const dialog = useRef<HTMLDialogElement>(null);
  // data-agent: create_areas
  useCommands([
    {
      title: "Create areas around the buses …",
      section: "Network",
      words: "shapes voronoi zones regions map nearest",
      run: createAreas,
    },
  ]);
  useEffect(() => {
    if (isOpen) dialog.current?.showModal();
    else dialog.current?.close();
  }, [isOpen]);
  return (
    <dialog ref={dialog} className="form-dialog" aria-label="Create areas" onClose={close}>
      {isOpen && <AreaForm />}
    </dialog>
  );
}

function AreaForm() {
  const [shapes, setShapes] = useState<Shapes | null>(null);
  const carriers = useGroups()?.groups.find(({ name }) => name === "bus_carrier")?.labels ?? [];
  /** What the user typed, or null while it follows what the areas are for. */
  const [layer, setLayer] = useState<string | null>(null);
  const [reference, setReference] = useState("Bus");
  const [carrier, setCarrier] = useState("");
  const [border, setBorder] = useState("");
  const [failure, setFailure] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const layers = shapes?.layers.map(({ name }) => name) ?? [];
  const name = layer ?? `${reference.toLowerCase()} areas`;
  useStayOpen(form, isBusy);
  useEffect(() => {
    callAction("get_shapes", { limit: 1 })
      .then(setShapes)
      .catch((error) => setFailure(String(error)));
  }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setIsBusy(true);
    try {
      const done = await callAction("create_areas", {
        layer: name,
        refers_to: reference,
        energy_carrier: carrier || null,
        within: border || null,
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
    <form ref={form} data-agent="create_areas" onSubmit={submit}>
      <h2>Create areas around the buses</h2>
      <p className="muted">Each point belongs to the nearest bus.</p>
      <label>
        One area for
        <select
          data-agent="create_areas.refers_to"
          value={reference}
          onChange={(e) => setReference(e.target.value)}
        >
          {(shapes?.references ?? ["Bus"]).map((each) => (
            <option key={each} value={each}>
              {each === "Bus" ? "Each bus" : `All buses with the same ${each}`}
            </option>
          ))}
        </select>
      </label>
      {carriers.length > 1 && (
        <label>
          Energy carrier
          <select
            data-agent="create_areas.energy_carrier"
            value={carrier}
            onChange={(e) => setCarrier(e.target.value)}
          >
            <option value="">{reference === "Bus" ? "The one at the most places" : "All"}</option>
            {carriers.map(({ name }) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </label>
      )}
      {layers.length > 0 && (
        <label>
          Border
          <select data-agent="create_areas.within" value={border} onChange={(e) => setBorder(e.target.value)}>
            <option value="">A little beyond the outer buses</option>
            {layers.map((each) => (
              <option key={each} value={each}>
                The shapes of {each}
              </option>
            ))}
          </select>
          {border && <small className="muted">Each shape is divided between its own buses.</small>}
        </label>
      )}
      <label>
        Layer
        <input data-agent="create_areas.layer" required value={name} onChange={(e) => setLayer(e.target.value)} />
      </label>
      {layers.includes(name.trim()) && <p>This replaces the layer that is there.</p>}
      {failure && (
        <p className="failure" role="alert">
          {failure}
        </p>
      )}
      <div className="actions">
        <button className="primary" disabled={isBusy}>{isBusy ? "Creating …" : "Create"}</button>
        <button data-agent="step" type="button" disabled={isBusy} onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  );
}
