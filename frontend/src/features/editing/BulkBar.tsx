import { inWords } from "../../ui/AttributeName";
import { useState, type FormEvent, type ReactNode } from "react";
import { callAction } from "../../core/api";
import type { Actions, Attribute, ComponentType, Item } from "../../core/generated";
import { act, showError, useStore } from "../../core/store";
import { editedScenario, setOnlyShown, useEditedScenarios, useOnlyShown } from "../../core/parts";
import { toValue } from "./cells";
import { chooseCsv } from "./series";

type Change = Actions["change_many"]["arguments"]["change"];

interface Props {
  type: ComponentType;
  columns: Attribute[];
  rows: Item[];
  chosen: Item[];
  isFiltered: boolean;
  note: string;
  onNote: (note: string) => void;
  children: ReactNode;
}

/** Changes one attribute of the selected rows, or of all that are shown. */
export function BulkBar(props: Props) {
  const { type, columns, rows, chosen, isFiltered, note, onNote, children } = props;
  const [name, setName] = useState(
    () => columns.find((a) => a.kind === "number" && !a.required)?.name ?? columns[0]?.name ?? "",
  );
  const [change, setChange] = useState<Change>("set");
  const [text, setText] = useState("");
  /** Ctrl+Z then takes the change back, and not what is typed here. */
  const [applied, setApplied] = useState<string | null>(null);
  const edited = useEditedScenarios();
  const onlyShown = useOnlyShown();
  const shownScenario = useStore((s) => s.session!.parts.scenario);
  const attribute = columns.find((a) => a.name === name);
  if (!attribute || rows.length === 0) return <div className="table-bar">{children}</div>;

  const targets = chosen.length > 0 ? chosen : rows;
  const scope = `${chosen.length > 0 ? "selected" : isFiltered ? "shown" : "all"} ${targets.length}`;
  const kind = attribute.kind === "number" ? change : "set";
  const apply = async (event: FormEvent) => {
    event.preventDefault();
    const value = toValue(text, attribute);
    if (value === undefined) return showError(new Error("Write true or false."));
    const names = targets.map((item) => item.name);
    if (await act("change_many", { type, names, attribute: name, change: kind, value, scenario: editedScenario() })) {
      setApplied(text);
      onNote(`Changed ${names.length}${edited ? ` ${edited}` : ""}.`);
    }
  };
  const importCsv = async () => {
    const csv = await chooseCsv();
    if (csv === null) return;
    try {
      const { imported, ignored, matched_by } = await callAction("import_time_series", {
        type,
        attribute: name,
        csv,
        scenario: editedScenario(),
      });
      const rest = ignored.length ? ` Not in the network: ${ignored.slice(0, 5).join(", ")}` : "";
      const more = ignored.length > 5 ? ` and ${ignored.length - 5} more` : "";
      const how = matched_by === "order" ? ", row by row" : "";
      onNote(`Imported ${imported.length} series${how}${edited ? `, ${edited}` : ""}.${rest}${more}`);
    } catch (error) {
      showError(error);
    }
  };

  return (
    <form data-agent="change_many" className="table-bar" onSubmit={apply} onChange={() => onNote("")}>
      <span className="muted">For {scope}:</span>
      <select data-agent="change_many.attribute" aria-label="Attribute" value={name} onChange={(e) => setName(e.target.value)}>
        {columns.map((a) => (
          <option key={a.name} value={a.name}>
            {inWords(a)}
          </option>
        ))}
      </select>
      <select
        data-agent="change_many.change"
        aria-label="Change"
        value={kind}
        disabled={attribute.kind !== "number"}
        onChange={(e) => setChange(e.target.value as Change)}
      >
        <option value="set">set to</option>
        <option value="multiply">multiply by</option>
        <option value="add">add</option>
      </select>
      <input
        data-agent="change_many.value"
        aria-label="Value"
        required={attribute.kind !== "text"}
        value={text}
        data-applied={text === applied}
        onChange={(e) => {
          setText(e.target.value);
          setApplied(null);
        }}
      />
      {shownScenario !== null && (
        <select
          data-agent="change_many.scenario"
          aria-label="Scenarios that change"
          value={String(onlyShown)}
          onChange={(e) => setOnlyShown(e.target.value === "true")}
        >
          <option value="false">in all scenarios</option>
          <option value="true">only in {shownScenario}</option>
        </select>
      )}
      <button>Apply</button>
      <span className="muted note" role="status">
        {note}
      </span>
      {attribute.time_series && (
        <button
          data-agent="import_time_series"
          type="button"
          title={`Set ${name} over time: one column for each ${type}, with its name in the first row`}
          onClick={importCsv}
        >
          Import CSV …
        </button>
      )}
      {children}
    </form>
  );
}
