import { useEffect, useRef, useState, type FormEvent } from "react";
import { callAction } from "../../core/api";
import { chooseDrawing } from "../../core/area";
import { useCommands } from "../../core/commands";
import type { CreatedAreas, Shapes } from "../../core/generated";
import { createAreas, drawLayer, useNewAreas } from "../../core/shapes";
import { inputsVersion, useStore } from "../../core/store";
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
  /** Set once they are created, if not all have one. */
  const [created, setCreated] = useState<CreatedAreas | null>(null);
  const version = useStore((s) => inputsVersion(s.session!));
  /** What the user typed, or null while it follows what the areas are for. */
  const [layer, setLayer] = useState<string | null>(null);
  const [reference, setReference] = useState("Bus");
  const [wantedCarrier, setCarrier] = useState("");
  const [wantedBorder, setBorder] = useState("");
  const [failure, setFailure] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const carriers = shapes?.carriers ?? [];
  const layers = shapes?.layers.map(({ name }) => name) ?? [];
  // What was chosen can be gone meanwhile.
  const carrier = carriers.includes(wantedCarrier) ? wantedCarrier : "";
  const border = layers.includes(wantedBorder) ? wantedBorder : "";
  const name = layer ?? `${reference.toLowerCase()} areas`;
  useStayOpen(form, isBusy);
  useEffect(() => {
    callAction("get_shapes", { limit: 1 })
      .then(setShapes)
      .catch((error) => setFailure(String(error)));
    // The agent can change the network meanwhile.
  }, [version]);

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
      if (!("layer" in done) || done.total_without === 0) return close();
      setCreated(done);
      setIsBusy(false);
    } catch (error) {
      setFailure(error instanceof Error ? error.message : String(error));
      setIsBusy(false);
    }
  };

  if (created) {
    const others = created.total_without - created.without.length;
    return (
      <>
        <h2>
          Created {created.created} {created.created === 1 ? "area" : "areas"}
        </h2>
        <p>
          Without an area: {created.without.join(", ")}
          {others > 0 && ` and ${others.toLocaleString()} more`}.
        </p>
        <p className="muted">
          They have no coordinates, share a place with another bus, or have no part of the border.
        </p>
        <div className="actions">
          <button data-agent="step" className="primary" autoFocus onClick={close}>
            Close
          </button>
        </div>
      </>
    );
  }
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
            {carriers.map((name) => (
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
