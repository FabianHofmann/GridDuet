import { SquareArrowOutUpRight } from "lucide-react";
import { batchOf, pickCase, runName, solvedRuns, type Batch } from "../../core/cases";
import { act, useStore } from "../../core/store";

const HINT = "Click to show it, or with Ctrl to compare it with the others in the statistics";

/** What to say of a run without results. */
const WITHOUT: Partial<Record<Batch["runs"][number]["status"], string>> = {
  failed: "no solution",
  running: "running",
  waiting: "waiting",
  cancelled: "not run",
};

/** The runs of the sensitivity or the workflow below their network: one that all views show, and what to compare with it. */
export function RunChoice() {
  const batch = useStore((s) => batchOf(s.session!));
  const results = useStore((s) => s.session!.results);
  const difference = useStore((s) => s.session!.parts.cases.difference);
  const solved = solvedRuns(batch);
  if (!batch || !results || solved.length === 0) return null;
  const { title, runs, now, is_apart, outdated } = batch;
  const own = is_apart ? null : now;
  /** Without a choice, the views show the network itself, which can be one of the runs. */
  const chosen = results.cases.runs.length > 0 ? results.cases.runs : own !== null ? [own] : [];
  const isAll = chosen.length === solved.length;
  const choose = (next: string[]) => {
    if (next.length === 0) return;
    void act("show_cases", { runs: next, difference: difference === "run" && next.length < 2 ? null : difference });
  };
  const shown = results.run;
  return (
    <div className="case-choice runs" role="group" aria-label={title}>
      <div className="case-title">
        <h4 title={title}>{title}</h4>
        {shown !== null && shown !== own && (
          <button
            data-agent="duplicate_network.run"
            className="quiet icon"
            aria-label={`Open ${runName(batch, shown)} as a network`}
            title={`Open ${runName(batch, shown)} as a network of its own, to edit or save it`}
            onClick={() => void act("duplicate_network", { run: shown })}
          >
            <SquareArrowOutUpRight />
          </button>
        )}
        {solved.length > 1 && (
          <button
            data-agent="show_cases.runs"
            className="link"
            onClick={() => choose(isAll ? chosen.slice(0, 1) : [...chosen, ...solved.filter((name) => !chosen.includes(name))])}
          >
            {isAll ? "Show one" : "Compare all"}
          </button>
        )}
      </div>
      <div className="chips">
        {is_apart && (
          <button
            data-agent="show_cases.runs"
            title="The results of the network itself, which are those of no run"
            aria-pressed={shown === null}
            onClick={() => void act("show_cases", { runs: [], difference: difference === "run" ? null : difference })}
          >
            As it is
          </button>
        )}
        {runs.map(({ name, status, message }) =>
          status === "solved" ? (
            <button
              data-agent="show_cases.runs"
              key={name}
              title={[
                name === now && !outdated ? !("unit" in batch) ? "It has optimized the network as it is" : "The value that the network has" : null,
                chosen.length > 1 && name === chosen[0] ? `${HINT}. The others are compared with this one` : HINT,
              ]
                .filter(Boolean)
                .join("\n")}
              aria-pressed={chosen.includes(name)}
              data-first={chosen.length > 1 && name === chosen[0]}
              onClick={(e) => choose(pickCase(chosen, name, e.ctrlKey || e.metaKey))}
            >
              {name}
            </button>
          ) : (
            <span key={name} className="without" title={message}>
              {name} <small>{WITHOUT[status]}</small>
            </span>
          ),
        )}
      </div>
      {outdated && <p className="muted none">The network has changed since these runs.</p>}
    </div>
  );
}
