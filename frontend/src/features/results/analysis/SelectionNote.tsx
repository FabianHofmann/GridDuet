import type { Ref } from "../../../core/generated";
import { refKey } from "../../../core/preview";
import { nameOf, useChosen } from "../chosen";
import { useResult } from "../useResult";
import { useChange, questionOf, type Resolved } from "./state";

const same = (a: Ref[], b: Ref[]) => {
  const keys = new Set(a.map(refKey));
  return a.length === b.length && b.every((ref) => keys.has(refKey(ref)));
};

/**
 * Says how the chart relates to the selection. It does not follow it, because a click on
 * the chart selects what is behind a mark, and the others should stay to compare.
 */
export function SelectionNote({ setup, only }: { setup: Resolved; only: Ref[] | null }) {
  const change = useChange();
  const { refs, name } = useChosen();
  const isSame = refs !== null && only !== null && same(refs, only);
  return (
    <p className="selection-note" role="note" aria-label="Selection">
      {refs && !isSame ? (
        <Apart setup={setup} only={only} refs={refs} name={name} />
      ) : (
        <span>
          {only ? `Shows only ${isSame ? name : nameOf(only)}.` : "This chart does not follow the selection."}
        </span>
      )}
      {only && (
        <button data-agent="show_statistics.components" onClick={() => change({ only: null, part: null })}>
          Show everything
        </button>
      )}
    </p>
  );
}

/** Something else is selected than what the chart shows. */
function Apart(props: { setup: Resolved; only: Ref[] | null; refs: Ref[]; name: string }) {
  const { setup, only, refs, name } = props;
  const change = useChange();
  const { metric } = setup;
  // Grouped as in the chart, because the two ends of a line cancel out in one group.
  const { data } = useResult("get_analysis", questionOf(setup, refs));
  if (data?.metric === metric.key && data.groups.length === 0)
    return (
      <span className="warning">
        Your selection, {name}, is not in this chart: no {metric.label[0]!.toLowerCase() + metric.label.slice(1)} here.
      </span>
    );
  return (
    <>
      <span>
        {only
          ? `Shows only ${nameOf(only)}, not your selection, ${name}.`
          : `This chart does not follow your selection, ${name}.`}
      </span>
      <button
        data-agent="show_statistics.components"
        title="A bus stands for everything at it"
        onClick={() => change({ only: refs, part: null })}
      >
        Only the selection
      </button>
    </>
  );
}
