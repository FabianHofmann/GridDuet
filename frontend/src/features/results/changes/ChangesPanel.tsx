import { ArrowLeftRight } from "lucide-react";
import { useEffect, useMemo } from "react";
import { refKey } from "../../../core/catalogue";
import { drawChanges, hasCases, nameOf, useChanges } from "../../../core/changes";
import type { ExplainedChanges, Finding, OneCase, TopicChanges } from "../../../core/generated";
import { openPanel } from "../../../core/opened";
import { useStore } from "../../../core/store";
import { Ask, Findings } from "../explain/ExplainPanel";
import { usePanelOpen } from "./CompareCases";
import "./changes.css";

const TOPICS: Record<TopicChanges["topic"], string> = {
  inputs: "What is different",
  costs: "Costs",
  supply: "Supply and demand",
  capacity: "Capacities",
  prices: "Prices",
  grid: "Full lines and links",
};

/** What differs between two scenarios or periods, from the inputs to their effects. */
export function ChangesPanel({ visible }: { visible: boolean }) {
  const session = useStore((s) => s.session!);
  const { data, isCurrent } = useChanges();
  const isPossible = hasCases(session);
  useEffect(() => {
    usePanelOpen.setState({ isOpen: visible && isPossible });
    return () => usePanelOpen.setState({ isOpen: false });
  }, [visible, isPossible]);
  if (!visible) return null;
  if (!isPossible)
    return (
      <p className="explain muted">
        Open another network, or add a scenario or an investment period under Cases. Then this says what it changes, and why.
      </p>
    );
  if (!data) return null;
  return (
    <div className="explain between-cases" data-waiting={!isCurrent}>
      <header>
        <h2>What changes</h2>
        {data.outdated && <span className="warning">outdated</span>}
      </header>
      <Choice data={data} />
      {data.has_results && session.results && <Draw />}
      <ChangesAnswer data={data} />
      <Ask
        about={`the change from ${nameOf(data.before)} to ${nameOf(data.after)}`}
        usual={`What changes from ${nameOf(data.before)} to ${nameOf(data.after)}, and why?`}
      />
    </div>
  );
}

function Choice({ data: { before, after, choices } }: { data: ExplainedChanges }) {
  const compare = (before: OneCase, after: OneCase) => useChanges.setState({ before, after });
  const pick = (label: string, chosen: OneCase, other: OneCase, change: (next: OneCase) => void) => (
    <select
      data-agent="show_changes.before show_changes.after"
      aria-label={label}
      value={nameOf(chosen)}
      onChange={(event) => change(choices.find((one) => nameOf(one) === event.target.value)!)}
    >
      {choices.map((one) => (
        <option key={nameOf(one)} disabled={nameOf(one) === nameOf(other)}>
          {nameOf(one)}
        </option>
      ))}
    </select>
  );
  return (
    <div className="changes-choice">
      {pick("From", before, after, (next) => compare(next, after))}
      <button
        data-agent="show_changes.before show_changes.after"
        className="quiet icon"
        aria-label="Swap"
        title="The other way round"
        onClick={() => compare(after, before)}
      >
        <ArrowLeftRight />
      </button>
      {pick("To", after, before, (next) => compare(before, next))}
    </div>
  );
}

function Draw() {
  const { isDrawn } = useChanges();
  return (
    <label className="changes-draw">
      <input
        data-agent="show_changes.draw"
        type="checkbox"
        checked={isDrawn}
        onChange={(event) => {
          drawChanges(event.target.checked);
          if (event.target.checked) openPanel("overview");
        }}
      />
      Colour the network by the change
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
