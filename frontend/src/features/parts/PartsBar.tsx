import { setOnlyShown, useOnlyShown } from "../../core/parts";
import { act, useStore } from "../../core/store";
import "./parts.css";

/** More choices than this go into a list. */
const MOST_BUTTONS = 5;

/** Chooses the scenario and the period that all views show. */
export function PartsBar() {
  const { scenarios, scenario } = useStore((s) => s.session!.parts);
  const results = useStore((s) => s.session!.results);
  const onlyShown = useOnlyShown();
  const periods = results?.periods ?? [];
  // After undo, the results can still have scenarios that the network has not.
  const onlyResults = scenario === null ? (results?.scenario ?? null) : null;
  if (scenario === null && onlyResults === null && periods.length === 0) return null;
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
      {results && results.period !== null && (
        <Choice
          label="Results of"
          options={periods.map(String)}
          value={String(results.period)}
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
        <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
          {options.map((option) => (
            <option key={option}>{option}</option>
          ))}
        </select>
      ) : (
        options.map((option) => (
          <button key={option} aria-pressed={option === value} onClick={() => onChange(option)}>
            {option}
          </button>
        ))
      )}
    </div>
  );
}
