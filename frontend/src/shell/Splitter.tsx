import type { KeyboardEvent, PointerEvent } from "react";
import { SMALLEST, setSplit, useSplit } from "../core/split";
import { useTold } from "../core/view";

const STEP = 0.05;

/** Divides the height between the drawing above it and the numbers below. */
export function Splitter() {
  const share = useSplit((s) => s.share);
  useTold("drawing_share", share);
  /** Where a height in the window is, as a part of both. */
  const partAt = (y: number, bar: HTMLElement) => {
    const all = bar.parentElement!.getBoundingClientRect();
    return (y - all.top) / all.height;
  };
  const now = (bar: HTMLElement) => {
    const { top } = bar.getBoundingClientRect();
    return partAt(top, bar);
  };
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (event.currentTarget.hasPointerCapture(event.pointerId)) setSplit(partAt(event.clientY, event.currentTarget));
  };
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const by = { ArrowUp: -STEP, ArrowDown: STEP }[event.key];
    if (by === undefined) return;
    event.preventDefault();
    setSplit((share ?? now(event.currentTarget)) + by);
  };
  return (
    <div
      data-agent="open_panel.drawing_share"
      className="splitter"
      role="separator"
      aria-orientation="horizontal"
      aria-label="Height of the network"
      aria-valuemin={SMALLEST * 100}
      aria-valuemax={(1 - SMALLEST) * 100}
      aria-valuenow={Math.round((share ?? 0.55) * 100)}
      tabIndex={0}
      title="Drag to give the network more or less room. A double-click brings the usual height back"
      onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
      onPointerMove={onPointerMove}
      onDoubleClick={() => setSplit(null)}
      onKeyDown={onKeyDown}
    />
  );
}
