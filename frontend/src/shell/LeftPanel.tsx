import { ChevronsLeft, ChevronsRight, Library, ListTree } from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import { flushSync } from "react-dom";
import { useArea } from "../core/area";
import { useCommands } from "../core/commands";
import { withKeys } from "../core/keys";
import { foldLeft, LISTS, NARROWEST, showList, useLeft, useList, WIDEST, widenLeft, type List } from "../core/left";
import { goTo, openPanel, useFocusRequest, useOpenRequest } from "../core/opened";
import { useTold } from "../core/view";
import { Slot } from "./Slot";

const FOLD = "Mod+B";
const CASES = "cases";
const isList = (id: string): id is List => id in LISTS;

/** Puts the cursor on what is shown of the cases. */
function focusCases() {
  document.querySelector<HTMLElement>(".cases .networks [aria-pressed=true]")?.focus();
  return true;
}

/** What to look at: the cases, and below them the groups or the components. It folds to a narrow strip. */
export function LeftPanel() {
  const { isFolded, width } = useLeft();
  const list = useList();
  const panel = useRef<HTMLDivElement>(null);
  /** The button that was pressed goes away, so the cursor moves to the one that undoes it. */
  const fold = (isFolded: boolean) => {
    const hadCursor = panel.current!.contains(document.activeElement);
    flushSync(() => foldLeft(isFolded));
    if (hadCursor) panel.current!.querySelector<HTMLElement>("[data-agent='open_panel.size']")?.focus();
  };
  useOpenRequest(
    (id) => id === CASES || isList(id),
    (id, size) => {
      if (isList(id)) showList(id);
      if (id === "outline" && useArea.getState().group !== "report") openPanel("report");
      foldLeft(size === "folded");
    },
  );
  useFocusRequest(isFolded ? undefined : CASES, focusCases);
  useTold("left", { list, size: isFolded ? "folded" : "normal", width: width ?? "usual" });
  // data-agent: open_panel.panel open_panel.size
  useCommands([
    { title: "Cases", section: "Go to", words: "networks scenarios periods left", run: () => goTo(CASES) },
    {
      title: isFolded ? "Open the panel on the left" : "Fold the panel on the left",
      section: "View",
      words: "cases groups components hide sidebar",
      keys: [FOLD],
      run: () => fold(!isFolded),
    },
  ]);
  return (
    <div className="left" ref={panel} data-folded={isFolded} style={width === null ? undefined : ({ "--left": `${width}px` } as CSSProperties)}>
      {isFolded ? (
        <div className="strip" role="toolbar" aria-label="Panel on the left" aria-orientation="vertical">
          <button
            data-agent="open_panel.size"
            title={withKeys("Open the panel on the left", FOLD)}
            onClick={() => fold(false)}
          >
            <ChevronsRight /> Open
          </button>
          <button data-agent="open_panel.panel" title="Networks, scenarios and periods" onClick={() => goTo(CASES)}>
            <Library /> Cases
          </button>
          <button data-agent="open_panel.panel" title={list === "outline" ? "The parts of the report" : "Groups and components"} onClick={() => goTo(list)}>
            <ListTree /> {list === "outline" ? "Outline" : "Network"}
          </button>
        </div>
      ) : (
        <button
          data-agent="open_panel.size"
          className="quiet icon fold-left"
          aria-label="Fold the panel on the left"
          title={withKeys("Fold", FOLD)}
          onClick={() => fold(true)}
        >
          <ChevronsLeft />
        </button>
      )}
      {/* It stays, because its commands also work while it is folded. */}
      <div className="left-lists" hidden={isFolded}>
        <Slot name="left" />
      </div>
      {!isFolded && <WidthBar />}
    </div>
  );
}

const STEP = 24;

/** The edge of the panel, to make it wider or narrower. */
function WidthBar() {
  const bar = useRef<HTMLDivElement>(null);
  const start = useRef({ x: 0, width: 0 });
  const [now, setNow] = useState(NARROWEST);
  const widthOf = () => bar.current!.parentElement!.offsetWidth;
  useEffect(() => {
    const observer = new ResizeObserver(() => bar.current && setNow(widthOf()));
    observer.observe(bar.current!.parentElement!);
    return () => observer.disconnect();
  }, []);
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const by = event.clientX - start.current.x;
    if (event.currentTarget.hasPointerCapture(event.pointerId) && by !== 0) widenLeft(start.current.width + by);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const by = { ArrowLeft: -STEP, ArrowRight: STEP }[event.key];
    if (by === undefined && event.key !== "Enter") return;
    event.preventDefault();
    widenLeft(by === undefined ? null : widthOf() + by);
  };
  return (
    <div
      ref={bar}
      data-agent="open_panel.left_width"
      className="widen"
      role="separator"
      aria-orientation="vertical"
      aria-label="Width of the panel on the left"
      aria-valuemin={NARROWEST}
      aria-valuemax={WIDEST}
      aria-valuenow={now}
      tabIndex={0}
      title="Drag to make the panel wider. A double-click or Enter brings the usual width back"
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        start.current = { x: event.clientX, width: widthOf() };
      }}
      onPointerMove={onPointerMove}
      onDoubleClick={() => widenLeft(null)}
      onKeyDown={onKeyDown}
    />
  );
}
