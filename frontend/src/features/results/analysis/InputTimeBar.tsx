import type { AnalysisChoices } from "../../../core/generated";
import { spans } from "../spans";
import { useChange, useSetup } from "./state";

/** Chooses which day, week or month a chart shows. The whole period needs no choice. */
export function InputTimeBar({ snapshots }: { snapshots: AnalysisChoices["snapshots"] }) {
  const change = useChange();
  const { span, at } = useSetup();
  const length = spans(snapshots).find(([name]) => name === span)?.[1];
  if (!length) return null;
  const last = Math.ceil(snapshots.count / length) - 1;
  const index = Math.min(last, Math.floor(at / length));
  const text = `${span} ${index + 1} of ${last + 1}`;
  return (
    <div className="time-bar">
      <input
        data-agent="show_statistics.snapshot"
        type="range"
        aria-label={span}
        aria-valuetext={text}
        min={0}
        max={last}
        value={index}
        onChange={(e) => change({ at: Number(e.target.value) * length })}
      />
      <span className="time">{text}</span>
    </div>
  );
}
