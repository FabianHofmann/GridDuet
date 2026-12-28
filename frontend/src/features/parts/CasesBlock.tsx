import { useArea } from "../../core/area";
import { caseChoices, countOf, pickCase } from "../../core/cases";
import { hasNetworks, hasPeriods } from "../../core/changes";
import { setOnlyShown, useOnlyShown } from "../../core/parts";
import { act, useStore } from "../../core/store";
import { NetworkList, NetworkMenu } from "./NetworkList";
import { PartsDialog } from "./PartsDialog";
import { openPanel } from "../../core/opened";
import { GitCompareArrows } from "lucide-react";
import "./parts.css";

const HINT = "Click to show it, or with Ctrl to compare it with the others in the statistics";

/** Chooses the networks, scenarios and periods: one that all views show, and what to compare with it. */
export function CasesBlock() {
  const session = useStore((s) => s.session!);
  const isOutput = useArea(({ group }) => group === "output");
  const { scenarios, periods, scenario, period, cases } = caseChoices(session, isOutput);
  const editable = session.parts.scenario;
  const onlyShown = useOnlyShown();
  const { difference } = cases;
  const count = countOf(cases);
  const isComparing = Object.values(count).some((number) => number > 1);
  const name = session.networks.find(({ id }) => id === session.network.id)!.name;
  const shown = [session.networks.length > 1 ? name : null, scenario, period].filter((one) => one !== null).join(", ");
  // What all views show has to be one of them, so the sums alone say what it is, too.
  const isApart = isComparing || (cases.expected && count.scenario === 1) || (cases.total && count.period === 1);

  const chooseScenarios = (scenarios: string[], expected: boolean) =>
    act("show_cases", {
      scenarios,
      expected,
      difference: difference === "scenario" && scenarios.length + Number(expected) < 2 ? null : difference,
    });
  const choosePeriods = (periods: number[], total: boolean) =>
    act("show_cases", {
      periods,
      total,
      difference: difference === "period" && periods.length + Number(total) < 2 ? null : difference,
    });

  return (
    <section className="block cases" aria-label="Cases">
      <header>
        <h3>Cases</h3>
        <span className="tools">
          <PartsDialog />
          <NetworkMenu />
        </span>
      </header>
      <NetworkList cases={cases} />
      {scenarios.length > 0 && (
        <Choice
          label="Scenario"
          options={scenarios}
          chosen={cases.scenarios}
          sum={{ label: "Expected", title: "The mean of all scenarios, weighted by their probability", isChosen: cases.expected }}
          onChange={chooseScenarios}
        />
      )}
      {periods.length > 0 && (
        <Choice
          label="Period"
          options={periods}
          chosen={cases.periods}
          sum={{ label: "All", title: "The sum over all periods: energy times their years, costs as in the objective", isChosen: cases.total }}
          onChange={choosePeriods}
        />
      )}
      {isApart && (
        <p className="muted none">
          {isComparing ? "Compared in Statistics" : "Only in Statistics"}. Other views show {shown}.
        </p>
      )}
      {(hasNetworks(session) || hasPeriods(session)) && (
        <button
          data-agent="open_panel.panel explain_changes"
          className="link what-changes"
          title={hasNetworks(session) ? "Opens Compare in Output: what differs between two networks, and why" : "Opens Pathway in Output: what changes from period to period, and why"}
          onClick={() => openPanel(hasNetworks(session) ? "compare" : "pathway")}
        >
          <GitCompareArrows /> What changes?
        </button>
      )}
      {editable !== null && (
        <div className="edited" role="group" aria-label="Edits change">
          <span className="muted">Edits change</span>
          {[false, true].map((only) => (
            <button
              data-agent="update_components.scenario"
              key={String(only)}
              aria-pressed={only === onlyShown}
              onClick={() => setOnlyShown(only)}
            >
              {only ? `only ${editable}` : "all scenarios"}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function Choice<T extends string | number>(props: {
  label: string;
  options: T[];
  chosen: T[];
  /** What adds up all of them. */
  sum: { label: string; title: string; isChosen: boolean };
  onChange: (chosen: T[], withSum: boolean) => void;
}) {
  const { label, options, chosen, sum, onChange } = props;
  const isAll = chosen.length === options.length;
  /** Something is always chosen. */
  const change = (next: T[], withSum: boolean) => {
    if (next.length > 0 || withSum) onChange(next, withSum);
  };
  return (
    <div className="case-choice" role="group" aria-label={label}>
      <div className="case-title">
        <h4>{label}</h4>
        {options.length > 1 && (
          <button
            data-agent="show_cases"
            className="link"
            onClick={() => onChange(isAll ? chosen.slice(0, 1) : [...chosen, ...options.filter((one) => !chosen.includes(one))], !isAll && sum.isChosen)}
          >
            {isAll ? "Show one" : "Compare all"}
          </button>
        )}
      </div>
      <div className="chips">
        {options.map((option) => (
          <button
            data-agent="show_cases"
            key={option}
            title={chosen.length > 1 && option === chosen[0] ? `${HINT}. The others are compared with this one` : HINT}
            aria-pressed={chosen.includes(option)}
            data-first={chosen.length > 1 && option === chosen[0]}
            onClick={(e) => {
              const add = e.ctrlKey || e.metaKey;
              change(pickCase(chosen, option, add), add && sum.isChosen);
            }}
          >
            {option}
          </button>
        ))}
        {options.length > 1 && (
          <button
            data-agent="show_cases"
            className="sum"
            title={sum.title}
            aria-pressed={sum.isChosen}
            onClick={(e) => (e.ctrlKey || e.metaKey ? change(chosen, !sum.isChosen) : onChange([], true))}
          >
            {sum.label}
          </button>
        )}
      </div>
    </div>
  );
}
