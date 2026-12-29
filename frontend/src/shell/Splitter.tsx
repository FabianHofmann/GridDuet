import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { SMALLEST, setSplit, useSplit } from "../core/split";
import { useTold } from "../core/view";

const STEP = 0.05;
/** The numbers below keep this height, see `style.css`. */
const BELOW = 76;

/** Divides the height between the drawing above it and the numbers below. */
export function Splitter() {
  const share = useSplit((s) => s.share);
  useTold("drawing_share", share ?? "usual");
  const bar = useRef<HTMLDivElement>(null);
  const heightOf = (element: Element | null) => element?.getBoundingClientRect().height ?? 0;
  /** The usual height depends on what is below. */
  const [measured, setMeasured] = useState(0.5);
  useEffect(() => {
    const drawing = bar.current!.previousElementSibling!;
    const measure = () => {
      const height = heightOf(drawing);
      setMeasured(height / (height + heightOf(bar.current?.nextElementSibling ?? null) || 1));
    };
    const observer = new ResizeObserver(measure);
    observer.observe(drawing);
    return () => observer.disconnect();
  }, []);
  /** In a low window, both together can be higher than the visible part before the first move. */
  const moveBy = (from: number, by: number) => {
    const room = bar.current!.parentElement!.clientHeight;
    const next = Math.min(from + by, room - BELOW);
    // It never moves the other way.
    if ((next - from) * by > 0) setSplit(next / room);
  };
  const start = useRef({ y: 0, height: 0 });
  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    event.currentTarget.setPointerCapture(event.pointerId);
    start.current = { y: event.clientY, height: heightOf(event.currentTarget.previousElementSibling) };
  };
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const { y, height } = start.current;
    const by = event.clientY - y;
    if (event.currentTarget.hasPointerCapture(event.pointerId) && by !== 0) moveBy(height, by);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      return setSplit(null);
    }
    const by = { ArrowUp: -STEP, ArrowDown: STEP }[event.key];
    if (by === undefined) return;
    event.preventDefault();
    moveBy(heightOf(event.currentTarget.previousElementSibling), by * event.currentTarget.parentElement!.clientHeight);
  };
  return (
    <div
      ref={bar}
      data-agent="open_panel.drawing_share"
      className="splitter"
      role="separator"
      aria-orientation="horizontal"
      aria-label="Height of the network"
      aria-valuemin={SMALLEST * 100}
      aria-valuemax={(1 - SMALLEST) * 100}
      aria-valuenow={Math.round((share ?? measured) * 100)}
      tabIndex={0}
      title="Drag to give the network more or less room. A double-click or Enter brings the usual height back"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onDoubleClick={() => setSplit(null)}
      onKeyDown={onKeyDown}
    />
  );
}
