import { useStore, act } from "../../core/store";
import { goTo } from "../../core/opened";
import type { Statistics } from "../../core/generated";
import { clock, isSameAs, type Previous } from "./previous";

/** What the small numbers beside the figures compare with, and a way to keep it. */
export function PreviousRun({ data, previous }: { data: Statistics; previous: Previous }) {
  const session = useStore((s) => s.session!);
  const kept = session.networks.find(({ id }) => id === previous.kept_as);
  const compare = async () => {
    if (!kept) return;
    await act("show_cases", { networks: [session.network.id, kept.id] });
    goTo("statistics");
  };
  return (
    <p className="muted previous-run">
      {isSameAs(data, previous) ? "The same numbers as in the run before" : "Changes since the run before"}
      {clock(previous.solved_at)}.{" "}
      {kept ? (
        <button data-agent="show_cases.networks" className="link" onClick={() => void compare()}>
          Compare with {kept.name}
        </button>
      ) : (
        <button
          data-agent="duplicate_network.previous_run"
          className="link"
          title="It stays open in Cases, with its inputs and results"
          onClick={() => void act("duplicate_network", { previous_run: true })}
        >
          Keep that run as a case
        </button>
      )}
    </p>
  );
}
