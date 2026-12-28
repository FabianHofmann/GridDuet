import { useEffect, useMemo, type ReactNode } from "react";
import { refKey } from "../../../core/catalogue";
import { drawChanges, namesOf, useChanges, type By } from "../../../core/changes";
import type { ExplainedChanges, Finding, TopicChanges } from "../../../core/generated";
import { useStore } from "../../../core/store";
import { AskButton, Findings } from "../explain/Explain";
import "./changes.css";

const TOPICS: Record<TopicChanges["topic"], string> = {
  inputs: "What is different",
  costs: "Costs",
  supply: "Supply and demand",
  capacity: "Capacities",
  prices: "Prices",
  grid: "Full lines and links",
};

/** What a view that compares two cases shows. Null while there is no answer. */
export function useView(by: By, visible: boolean) {
  useEffect(() => {
    if (!visible) return;
    useChanges.setState({ by });
    return () => useChanges.setState({ by: null });
  }, [by, visible]);
  const answer = useChanges(({ answers }) => answers[by]);
  const asked = useChanges((s) => s.asked);
  return answer && visible ? { data: answer.data, isCurrent: answer.asked === asked } : null;
}

/** The line above: what is compared, and what one can do with it. */
export function Header({ data, isCurrent, children }: { data: ExplainedChanges; isCurrent: boolean; children: ReactNode }) {
  const hasResults = useStore((s) => s.session!.results !== null);
  const { before, after, same } = namesOf(data);
  return (
    <header>
      {children}
      {same && <span className="muted">in {same}</span>}
      {data.outdated && <span className="warning">outdated</span>}
      {data.has_results && hasResults && <Draw />}
      <span className="spacer" />
      <AskButton isReady={isCurrent} question={`What changes from ${before} to ${after}${same && ` in ${same}`}, and why?`} />
    </header>
  );
}

function Draw() {
  const { isDrawn } = useChanges();
  return (
    <label className="changes-draw" title="Buses by the change of their price, lines and links by the change of their use">
      <input
        data-agent="show_changes.draw"
        type="checkbox"
        checked={isDrawn}
        onChange={(event) => drawChanges(event.target.checked)}
      />
      Colour the network
    </label>
  );
}

/** The sentences, without anything to change or ask. */
export function ChangesAnswer({ data: { topics, note } }: { data: ExplainedChanges }) {
  const items = useStore((s) => s.items);
  /** The other network can have components that this one has not. Those cannot be selected. */
  const known = useMemo(() => new Set(items.map(refKey)), [items]);
  const shown = (findings: Finding[]) =>
    findings.map((each) => ({ ...each, components: each.components.filter((ref) => known.has(refKey(ref))) }));
  return (
    <>
      {note && <p className="muted">{note}</p>}
      {topics.length === 0 && <p>Nothing differs between these two.</p>}
      {topics.map(({ topic, findings, left_out }) => (
    <section key={topic}>
      <h3>{TOPICS[topic]}</h3>
      <Findings findings={shown(findings)} />
      {left_out > 0 && <p className="muted">And {left_out.toLocaleString()} smaller {left_out === 1 ? "change" : "changes"}.</p>}
    </section>
      ))}
    </>
  );
}
