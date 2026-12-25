import { setOnlyShown, useOnlyShown } from "../../core/parts";
import { useArea } from "../../core/area";
import { act, useStore } from "../../core/store";
import "./parts.css";

/** More choices than this go into a list. */
const MOST_BUTTONS = 5;

/** Chooses the scenario and the period that all views show. */
export function PartsBar() {
  const { scenarios, scenario } = useStore((s) => s.session!.parts);
  const results = useStore((s) => s.session!.results);
  const onlyShown = useOnlyShown();
  // The network itself is the same in all periods.
  const isResults = useArea(({ group }) => group === "results");
  const period = isResults ? (results?.period ?? null) : null;
  // After undo, the results can still have scenarios that the network has not.
  const onlyResults = isResults && scenario === null ? (results?.scenario ?? null) : null;
  if (scenario === null && onlyResults === null && period === null) return null;
  return (
    <div className="parts">
      {scenario !== null && (
        <>
          <Choice
            label="Scenario"
            options={scenarios.map(({ name }) => name)}
            value={scenario}
            onChange={(next) => act("show_part", { scenario: next })}
          />
          <Choice
            label="Edits change"
            options={["all scenarios", `only ${scenario}`]}
            value={onlyShown ? `only ${scenario}` : "all scenarios"}
            onChange={(next) => setOnlyShown(next !== "all scenarios")}
          />
        </>
      )}
      {onlyResults !== null && (
        <Choice
          label="Results of scenario"
          options={results!.scenarios}
          value={onlyResults}
          onChange={(next) => act("show_part", { scenario: next })}
        />
      )}
      {period !== null && (
        <Choice
          label="Results of"
          options={results!.periods.map(String)}
          value={String(period)}
          onChange={(next) => act("show_part", { period: Number(next) })}
        />
      )}
    </div>
  );
}

function Choice(props: {
  label: string;
  options: string[];
  value: string;
  onChange: (next: string) => void;
}) {
  const { label, options, value, onChange } = props;
  return (
    <div className="part" role="group" aria-label={label}>
      <span className="muted">{label}</span>
      {options.length > MOST_BUTTONS ? (
        <select data-agent="show_part update_components.scenario" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
          {options.map((option) => (
            <option key={option}>{option}</option>
          ))}
        </select>
      ) : (
        options.map((option) => (
          <button data-agent="show_part update_components.scenario" key={option} aria-pressed={option === value} onClick={() => onChange(option)}>
            {option}
          </button>
        ))
      )}
    </div>
  );
}
