import { useEffect, useMemo, useRef, useState } from "react";
import { callAction } from "../../core/api";
import type { Attribute } from "../../core/generated";
import { useRequest } from "../../core/opened";
import { useTold } from "../../core/view";
import { inputsVersion, loadSchema, showError, useStore } from "../../core/store";
import { editedScenario } from "../../core/parts";
import { useShortTime } from "../../ui/useShortTime";
import { formatShort } from "../../ui/scale";
import { isOther } from "../../ui/AttributeName";
import { TimeChart } from "../../ui/TimeChart";
import { chooseCsv, openSeries, parseSeries, repeat, seriesText, useSeries, type SeriesRef } from "./series";
import "./editing.css";

/** A dialog for one time series: a chart, its values, and import from CSV. */
export function SeriesEditor() {
  const open = useSeries((s) => s.open);
  const scenario = useStore((s) => s.session!.parts.scenario);
  const dialog = useRef<HTMLDialogElement>(null);
  const isEdited = useSeries((s) => s.isEdited);
  // Another series waits until the user has saved or closed this one.
  useRequest("show_time_series", openSeries, { ready: !open || !isEdited });
  useTold("time_series", open);
  useEffect(() => {
    if (open) dialog.current?.showModal();
    else dialog.current?.close();
  }, [open]);
  return (
    <dialog
      ref={dialog}
      className="wide"
      aria-label="Time series"
      // The event comes late, when another series may be open already.
      onClose={(e) => !e.currentTarget.open && openSeries(null)}
    >
      {open && <Series key={`${scenario} ${open.type} ${open.name} ${open.attribute}`} of={open} />}
    </dialog>
  );
}

function Series({ of }: { of: SeriesRef }) {
  const { type, name, attribute } = of;
  const version = useStore((s) => inputsVersion(s.session!));
  const schema = useStore((s) => s.schemas[type])?.find((a) => a.name === attribute);
  const [labels, setLabels] = useState<string[]>([]);
  const shortTime = useShortTime(labels);
  const [text, setText] = useState("");
  /** What the network has. A change by the agent does not replace what the user types. */
  const known = useRef("");
  const [factor, setFactor] = useState("");
  const [hover, setHover] = useState<number | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => void loadSchema(type), [type]);
  useEffect(() => useSeries.setState({ isEdited: text !== known.current }), [text]);
  useEffect(() => {
    let current = true;
    callAction("get_components", { type, names: [name], include_series: true })
      .then(({ items: [item], snapshots = [] }) => {
        if (!current) return;
        if (!item) return openSeries(null);
        setLabels(snapshots);
        const next = stored(item.series?.[attribute] ?? item.values[attribute], schema);
        const before = known.current;
        known.current = next;
        setText((now) => (now === before ? next : now));
      })
      .catch(showError);
    return () => {
      current = false;
    };
  }, [version, schema?.name]);

  const { values, wrong } = useMemo(() => parseSeries(text), [text]);
  const count = labels.length;
  const isComplete = values.length === count || values.length === 1;
  const canRepeat = values.length > 1 && values.length < count;
  const line = useMemo(
    () => (isComplete ? repeat(values, count) : null),
    [values, isComplete, count],
  );
  if (!schema || count === 0) return null;

  const attempt = async (work: () => Promise<unknown>) => {
    try {
      await work();
      setFailure(null);
      return true;
    } catch (error) {
      setFailure(error instanceof Error ? error.message : String(error));
      return false;
    }
  };
  const save = async () => {
    const value = values.length === 1 ? values[0]! : values;
    const component = { type, name, values: { [attribute]: value } };
    if (await attempt(() => callAction("update_components", { scenario: editedScenario(), components: [component] })))
      openSeries(null);
  };
  const importCsv = async () => {
    const csv = await chooseCsv();
    if (csv === null) return;
    // The import replaces what is written here.
    const before = text;
    setText(known.current);
    if (
      !(await attempt(() =>
        callAction("import_time_series", { type, attribute, csv, names: [name], scenario: editedScenario() }),
      ))
    )
      setText(before);
  };

  return (
    <>
      <h2>
        {schema?.label ?? attribute} of {name} {isOther(schema) && <small className="muted">{attribute}</small>}
        {schema.unit && <small>, {schema.unit}</small>}
      </h2>
      <p className="muted">{schema.description}</p>
      <div className="series-editor">
        <textarea
          data-agent="step"
          aria-label="Values"
          spellCheck={false}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <div>
          {line ? (
            <TimeChart
              title={`${attribute} of ${name}`}
              height={210}
              labels={labels}
              line={line}
              hover={hover}
              onHover={setHover}
              cursor={null}
              onPick={() => undefined}
            />
          ) : (
            <p className="no-chart muted">
              {wrong !== null ? `“${wrong}” is not a number. Write 1.5, for example.` : `There must be ${count} values, or one.`}
            </p>
          )}
          <p className="readout" role="status">
            {line && hover !== null
              ? `${shortTime(labels[hover]!)}: ${formatShort(line[hover]!)}`
              : values.length === 1
                ? "The same value for all snapshots"
                : `${values.length} of ${count} values`}
          </p>
          <div className="actions">
            <button data-agent="import_time_series" onClick={importCsv}>Import CSV …</button>
            {canRepeat && (
              <button data-agent="step" onClick={() => setText(seriesText(repeat(values, count)))}>
                Repeat to fill {count}
              </button>
            )}
            <form
              data-agent="change_many.change"
              className="scale"
              onSubmit={(e) => {
                e.preventDefault();
                setText(seriesText(values.map((value) => value * Number(factor))));
                setFactor("");
              }}
            >
              <input
                data-agent="step"
                type="number"
                step="any"
                required
                placeholder="1.1"
                aria-label="Factor"
                value={factor}
                onChange={(e) => setFactor(e.target.value)}
              />
              <button disabled={values.length === 0}>Multiply</button>
            </form>
          </div>
        </div>
      </div>
      {failure && (
        <p className="failure" role="alert">
          {failure}
        </p>
      )}
      <div className="actions">
        <button data-agent="update_components" className="primary" disabled={!isComplete} onClick={save}>
          Save
        </button>
        <button data-agent="step" onClick={() => openSeries(null)}>Cancel</button>
      </div>
    </>
  );
}

function stored(value: unknown, schema?: Attribute): string {
  if (Array.isArray(value)) return value.map((v) => v ?? "").join("\n");
  return String(value ?? schema?.default ?? "");
}
