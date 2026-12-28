import { compare, periodsOf } from "../../../core/changes";
import type { ExplainedChanges, ShownCases, ShowStatisticsArgs } from "../../../core/generated";
import { useStore } from "../../../core/store";
import { Chart, EMPTY } from "../report/content";
import { ChangesAnswer, Header, useView } from "./Changes";

/** What the charts show of all periods. */
const OF_RESULTS: ShowStatisticsArgs["metric"][] = ["capacity", "supply", "total_cost"];
const OF_INPUTS: ShowStatisticsArgs["metric"][] = ["demand", "installed_capacity"];

/** How one network develops over its investment periods, and what changes from one to another. */
export default function PathwayPanel({ visible }: { visible: boolean }) {
  const view = useView("period", visible);
  if (!view) return null;
  const { data, isCurrent } = view;
  return (
    <div className="explain between-cases" data-waiting={!isCurrent}>
      <Header data={data} isCurrent={isCurrent}>
        <Steps data={data} />
      </Header>
      <div className="pathway">
        <Charts />
        <div className="pathway-answer">
          <h2>
            From {data.before.period} to {data.after.period}
          </h2>
          <ChangesAnswer data={data} />
        </div>
      </div>
    </div>
  );
}

/** From each period to the next one, and over all of them. */
function Steps({ data: { before, after } }: { data: ExplainedChanges }) {
  const years = periodsOf(useStore((s) => s.session!));
  const steps = years.slice(1).map((year, i) => [years[i]!, year] as const);
  if (steps.length > 1) steps.push([years[0]!, years.at(-1)!]);
  return (
    <div className="chips" role="group" aria-label="Step">
      {steps.map(([from, to]) => (
        <button
          data-agent="show_changes.before show_changes.after"
          key={`${from} ${to}`}
          aria-pressed={before.period === from && after.period === to}
          onClick={() => compare("period", { before: { period: from }, after: { period: to } })}
        >
          {from} → {to}
        </button>
      ))}
    </div>
  );
}

/** Each period is a bar, split by technology. */
function Charts() {
  const session = useStore((s) => s.session!);
  const { results, parts, network } = session;
  const scenario = results ? results.scenario : parts.scenario;
  const cases: ShownCases = {
    networks: [network.id],
    scenarios: scenario === null ? [] : [scenario],
    expected: false,
    periods: periodsOf(session),
    total: false,
    difference: null,
  };
  return (
    <div className="pathway-charts">
      {(results ? OF_RESULTS : OF_INPUTS).map((metric) => (
        <Chart
          key={`${metric} ${JSON.stringify(cases)}`}
          block={{ ...EMPTY, kind: "chart", metric, group_by: "period", split_by: "carrier", cases }}
        />
      ))}
    </div>
  );
}
