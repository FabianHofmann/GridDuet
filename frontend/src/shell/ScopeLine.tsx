import { ChevronRight, GitCompareArrows, X } from "lucide-react";
import { useRef } from "react";
import { useArea } from "../core/area";
import { batchOf, caseChoices } from "../core/cases";
import type { SessionState } from "../core/generated";
import { listOf } from "../core/chosen";
import { useMarkedNames } from "../core/marks";
import { goTo, openPanel } from "../core/opened";
import type { Panel } from "../core/panels";
import { showSelection, useScope } from "../core/scope";
import { select, useStore } from "../core/store";

/** The cases that the statistics show, and the one that all other views show. */
function casesOf(session: SessionState, isOutput: boolean) {
  const { scenarios, periods, scenario, period, run, cases } = caseChoices(session, isOutput);
  const nameOf = (id: number) => session.networks.find((network) => network.id === id)?.name || "Unnamed network";
  const { id } = session.network;
  const batch = batchOf(session);
  const networks = (cases.networks.length > 0 ? cases.networks : [id]).map(nameOf);
  const chosen = [
    networks,
    cases.runs.length > 1 && batch
      ? [session.workflow ? `${cases.runs.length} stages` : `${batch.title}, ${cases.runs.length} runs`]
      : run === null ? [] : [run],
    [...(scenarios.length > 0 ? cases.scenarios : []), ...(cases.expected ? ["Expected"] : [])],
    [...(periods.length > 0 ? cases.periods.map(String) : []), ...(cases.total ? ["All periods"] : [])],
  ];
  return {
    one: [nameOf(id), run, scenario, period].filter((part) => part !== null).join(" · "),
    compared: chosen.filter((part) => part.length > 0).map((part) => part.join(", ")).join(" · "),
    isComparing: cases.runs.length > 1 || chosen.some((part) => part.length > 1),
  };
}

/** Says for every view which case and which part of the network it shows, at the same place. */
export function ScopeLine({ panel }: { panel: Panel | undefined }) {
  const session = useStore((s) => s.session!);
  const isOutput = useArea(({ group }) => group !== "prepare");
  const { shown, picked } = useScope();
  const { one, compared, isComparing } = casesOf(session, isOutput);
  const isOfCharts = panel?.scope === "charts";
  const whole = typeof panel?.scope === "object" ? panel.scope.whole : null;
  const caseButton = useRef<HTMLButtonElement>(null);
  // Only the charts stay as they are when one selects in them.
  const { refs, name } = isOfCharts ? shown : (picked ?? shown);
  const cases = isOfCharts ? compared : one;
  const names = useMarkedNames();
  const pickedName = names ? listOf(names) : picked?.name;
  return (
    <div className="scope-line" role="group" aria-label="What this shows">
      <button
        ref={caseButton}
        data-agent="open_panel.panel"
        className="case"
        title={`${cases}\nChoose what to show under Cases`}
        onClick={() => goTo("cases")}
      >
        {cases}
      </button>
      <ChevronRight />
      {whole !== null || refs === null ? (
        <span className="muted">Whole network</span>
      ) : (
        <span className="selected">
          <strong title={name}>{name}</strong>
          <button
            data-agent="select show_overview.components show_statistics.components"
            className="quiet icon"
            aria-label="Show the whole network"
            title="Show the whole network"
            onClick={() => {
              // This button goes away, and the cursor stays in the line.
              caseButton.current?.focus();
              select([]);
            }}
          >
            <X />
          </button>
        </span>
      )}
      <span className="spacer" />
      {isOfCharts && picked?.refs ? (
        <>
          <span className="in-chart" title={`Selected in the chart: ${pickedName}`}>
            Selected: <strong>{pickedName}</strong>
          </span>
          <button
            data-agent="show_statistics.components"
            className="link"
            title={`Show only ${pickedName} in the charts`}
            onClick={showSelection}
          >
            Only the selection
          </button>
        </>
      ) : isComparing && !isOfCharts && whole === null ? (
        <button
          data-agent="open_panel.panel"
          className="link"
          title={compared}
          onClick={() => openPanel(isOutput ? "statistics" : "input_statistics")}
        >
          <GitCompareArrows /> Compare the cases in Statistics
        </button>
      ) : (
        <small>{whole ?? (refs === null ? "Select something to see only that" : "")}</small>
      )}
    </div>
  );
}
