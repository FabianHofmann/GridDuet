import { useMemo } from "react";
import { refKey } from "../../../core/catalogue";
import type { Finding, TopicChanges } from "../../../core/generated";
import { useStore } from "../../../core/store";
import { Findings } from "../explain/Explain";

const TOPICS: Record<TopicChanges["topic"], string> = {
  inputs: "What is different",
  costs: "Costs",
  supply: "Supply and demand",
  capacity: "Capacities",
  prices: "Prices",
  grid: "Full lines and links",
};

/** What differs between two cases, from the inputs to their effects. */
export function ChangesAnswer({ topics, note }: { topics: TopicChanges[]; note: string }) {
  const items = useStore((s) => s.items);
  /** The other network can have components that this one has not. Those cannot be selected. */
  const known = useMemo(() => new Set(items.map(refKey)), [items]);
  const shown = (findings: Finding[]) =>
    findings.map((each) => ({ ...each, components: each.components.filter((ref) => known.has(refKey(ref))) }));
  return (
    <div className="explain">
      {note && <p className="muted">{note}</p>}
      {topics.length === 0 && <p>Nothing differs between these two.</p>}
      {topics.map(({ topic, findings, left_out }) => (
        <section key={topic}>
          <h3>{TOPICS[topic]}</h3>
          <Findings findings={shown(findings)} />
          {left_out > 0 && (
            <p className="muted">
              And {left_out.toLocaleString()} smaller {left_out === 1 ? "change" : "changes"}.
            </p>
          )}
        </section>
      ))}
    </div>
  );
}
