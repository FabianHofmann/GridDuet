import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { refKey, type Element } from "../../core/catalogue";
import { pickDrawn } from "../../core/draft";
import { openMenu } from "../../core/menu";
import { SIGNS, type Kinds } from "../../core/preview";
import { kindOf } from "../../core/sketch";
import { useStore } from "../../core/store";
import { TypeDot } from "../../ui/TypeDot";
import type { Site } from "./arrange";

/** In milliseconds. The pointer has to rest, so it can cross a bus without opening its card. */
const OPEN_AFTER = 200;
/** Enough to get from the bus to its card, also across another bus. */
const CLOSE_AFTER = 350;
/** Shorter, because the card can cover another bus. */
const EXIT_AFTER = 150;
/** In pixels. */
const WIDTH = 270;
const HEIGHT = 340;
const GAP = 16;
const EDGE = 8;
/** At one place can be thousands. */
const MOST_ROWS = 150;

/** What the pointer is on, and where its bus is in the window. */
interface Pointed {
  place: string;
  /** What is right under the pointer, such as a badge for several generators. */
  elements: Element[];
  x: number;
  y: number;
}

/** Decides when the card of a place opens and closes. The functions stay the same. */
export function useSiteCard() {
  const [shown, setShown] = useState<Pointed | null>(null);
  const actions = useMemo(() => {
    let open: Pointed | null = null;
    /** The map can say that the pointer has left it after the card says that it is there. */
    let isInside = false;
    /** What happens next, unless the pointer goes elsewhere. */
    let next: { place: string | null; timer: number } | null = null;
    /** Closed with Escape. Its card stays away until the pointer has left. */
    let dismissed: string | null = null;
    const stay = () => {
      if (next) clearTimeout(next.timer);
      next = null;
    };
    const show = (pointed: Pointed | null) => {
      stay();
      if (!pointed) isInside = false;
      if (pointed && open?.elements === pointed.elements) return;
      open = pointed;
      setShown(pointed);
    };
    const later = (pointed: Pointed | null, wait: number) => {
      stay();
      next = { place: pointed?.place ?? null, timer: window.setTimeout(() => show(pointed), wait) };
    };
    return {
      point(pointed: Pointed) {
        if (dismissed === pointed.place) return;
        dismissed = null;
        if (open?.place === pointed.place) show(pointed);
        else later(pointed, open ? CLOSE_AFTER : OPEN_AFTER);
      },
      leave() {
        if (isInside) return;
        dismissed = null;
        if (!open) stay();
        else if (!next || next.place !== null) later(null, CLOSE_AFTER);
      },
      enter() {
        isInside = true;
        stay();
      },
      exit() {
        isInside = false;
        later(null, EXIT_AFTER);
      },
      dismiss() {
        dismissed = open?.place ?? null;
        show(null);
      },
      close: () => show(null),
    };
  }, []);
  useEffect(() => actions.close, []);
  const isShown = shown !== null;
  useEffect(() => {
    if (!isShown) return;
    const stop = new AbortController();
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      // The next one clears the selection.
      event.stopPropagation();
      actions.dismiss();
    };
    // data-agent: page
    window.addEventListener("keydown", onKey, { capture: true, signal: stop.signal });
    return () => stop.abort();
  }, [isShown]);
  return { shown, ...actions };
}

interface Props extends Pointed {
  sites: Site[];
  kinds: Kinds;
  factsOf: (element: Element) => string[];
  onEnter: () => void;
  onLeave: () => void;
}

/** Lists each bus of one place with what is attached to it, large enough to click. */
export function SiteCard({ x, y, elements, sites, kinds, factsOf, onEnter, onLeave }: Props) {
  const selection = useStore((s) => s.session!.selection);
  const selected = useMemo(() => new Set(selection.map(refKey)), [selection]);
  const pointed = useRef<HTMLButtonElement>(null);
  const hovered = new Set(elements);
  const rows = sites.flatMap(({ element, attached }) => [
    { element, isAttached: false },
    ...attached.map((element) => ({ element, isAttached: true })),
  ]);
  const first = rows.findIndex(({ element }) => hovered.has(element));
  useEffect(() => {
    // In braces, because newer browsers return a promise, which React would call at the end.
    pointed.current?.scrollIntoView({ block: "nearest" });
  }, [rows[first]?.element]);
  if (rows.length === 0) return null;
  // In a very long list, start at what the pointer is on.
  const start = first < MOST_ROWS ? 0 : first;

  // Below the bus, so that its dot and its badges stay visible, or else above.
  const below = window.innerHeight - y - GAP - EDGE;
  const above = y - GAP - EDGE;
  const isBelow = below >= HEIGHT || below >= above;
  const style = {
    width: WIDTH,
    left: Math.max(EDGE, Math.min(x - 24, window.innerWidth - WIDTH - EDGE)),
    maxHeight: Math.min(HEIGHT, isBelow ? below : above),
    ...(isBelow ? { top: y + GAP } : { bottom: window.innerHeight - y + GAP }),
  };
  return createPortal(
    <div
      className="site-card"
      role="group"
      aria-label={`At ${sites[0]!.element.name}`}
      style={style}
      onPointerEnter={onEnter}
      onPointerLeave={onLeave}
    >
      {rows.slice(start, start + MOST_ROWS).map(({ element, isAttached }, index) => {
        const { type, name, items, kind } = element;
        const proposed = kindOf(items, kinds);
        const carrier = items[0]?.values.carrier;
        const sort = String(kind ?? carrier ?? "");
        // Many names say it already, and need the room.
        const isKnown = name.toLowerCase().includes(sort.toLowerCase());
        const about = [isKnown ? "" : sort, ...factsOf(element)].filter(Boolean).join(", ");
        return (
          <button
            key={`${index} ${type} ${name}`}
            ref={start + index === first ? pointed : undefined}
            data-agent="select"
            className={isAttached ? "attached" : undefined}
            data-pointed={isAttached && hovered.has(element)}
            data-proposed={proposed}
            aria-pressed={items.length > 0 && items.every((item) => selected.has(refKey(item)))}
            title={`${kind ?? type} ${name}`}
            onClick={(event) => pickDrawn([element], event.ctrlKey || event.metaKey)}
            onContextMenu={(event) => openMenu(event, items, () => pickDrawn([element], false))}
          >
            <TypeDot type={type} symbol of={[{ name }]} />
            <span className="name">{proposed && `${SIGNS[proposed]} `}{name}</span>
            {about && <small>{about}</small>}
          </button>
        );
      })}
      {rows.length > MOST_ROWS && (
        <p>and {(rows.length - MOST_ROWS).toLocaleString()} more, see Components on the left</p>
      )}
    </div>,
    document.body,
  );
}
