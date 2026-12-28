import { ArrowLeftRight } from "lucide-react";
import { compare } from "../../../core/changes";
import type { ExplainedChanges, OneCase } from "../../../core/generated";
import { useStore } from "../../../core/store";
import { ChangesAnswer, Header, useView } from "./Changes";

/** What differs between two open networks, from the inputs to their effects. */
export function ComparePanel({ visible }: { visible: boolean }) {
  const view = useView("network", visible);
  if (!view) return null;
  const { data, isCurrent } = view;
  return (
    <div className="explain between-cases" data-waiting={!isCurrent}>
      <Header data={data} isCurrent={isCurrent}>
        <Choice data={data} />
      </Header>
      <div className="changes-answer">
        <ChangesAnswer data={data} />
      </div>
    </div>
  );
}

function Choice({ data: { before, after } }: { data: ExplainedChanges }) {
  const networks = useStore((s) => s.session!.networks);
  const pick = (label: string, chosen: OneCase, other: OneCase, change: (next: OneCase) => void) => (
    <select
      data-agent="show_changes.before show_changes.after"
      aria-label={label}
      value={chosen.network!}
      // In the scenario and period that the views show.
      onChange={(event) => change({ network: Number(event.target.value) })}
    >
      {networks.map(({ id, name }) => (
        <option key={id} value={id} disabled={id === other.network}>
          {name}
        </option>
      ))}
    </select>
  );
  const only = ({ network }: OneCase): OneCase => ({ network });
  return (
    <div className="changes-choice">
      {pick("From", before, after, (next) => compare("network", { before: next, after: only(after) }))}
      <button
        data-agent="show_changes.before show_changes.after"
        className="quiet icon"
        aria-label="Swap"
        title="The other way round"
        onClick={() => compare("network", { before: after, after: before })}
      >
        <ArrowLeftRight />
      </button>
      {pick("To", after, before, (next) => compare("network", { before: only(before), after: next }))}
    </div>
  );
}
