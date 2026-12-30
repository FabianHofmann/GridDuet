import { Handle, Position, type NodeProps } from "@xyflow/react";
import { createContext, useContext } from "react";
import type { Element } from "../../core/catalogue";
import type { useDrawnChanges } from "../../core/changes";
import { css, isLight, palette } from "../../core/colors";
import type { Exchange, Ref } from "../../core/generated";
import { draftBuses, pickDrawn } from "../../core/draft";
import { openComposite } from "../../core/drawn";
import { refKey } from "../../core/preview";
import { kindOf } from "../../core/sketch";
import { useStore } from "../../core/store";
import { inWords, signed } from "../../ui/exchange";
import { TypeDot } from "../../ui/TypeDot";
import { WIDTH } from "./layout";
import { type BusNode, type FrameNode, asStyle, height, shown } from "./network";
import { onKeyOf, onlyComposite, openParts, openMenuOf } from "./clicks";

/** Whether what is not selected fades. */
export const Fading = createContext(false);
/** Whether the text is too small to read. */
export const Far = createContext(false);
/** Whether a bus stands for everything at it, as in the numbers of the results. */
export const Together = createContext(false);
/** What the colours say about a bus while the drawing compares two cases. */
export const Changed = createContext<ReturnType<typeof useDrawnChanges>>(null);
/** What each composite gives and takes, if the drawing has results. */
export const Exchanges = createContext<Map<string, Exchange[]>>(new Map());

/** What is selected, to look it up. All cards ask for it with each change. */
let lookup: { selection: Ref[]; keys: Set<string> } = { selection: [], keys: new Set() };
function keysOf(selection: Ref[]): Set<string> {
  if (lookup.selection !== selection) lookup = { selection, keys: new Set(selection.map(refKey)) };
  return lookup.keys;
}

/** Shows a bus, or a composite between several buses. */
function BusCard({ data: { spot, assets, kinds } }: NodeProps<BusNode>) {
  const { element } = spot;
  const isBus = element.type === "Bus";
  const own = element.items;
  const all = [...own, ...assets.flatMap(({ items }) => items)];
  const far = useContext(Far);
  // A plain text, so that only the cards with a change are drawn again.
  const chosen = useStore((s) => {
    const keys = keysOf(s.session!.selection);
    return all.map(refKey).filter((key) => keys.has(key)).join("\n");
  }).split("\n");
  const isDrafted = useStore((s) => draftBuses(s.draft).includes(spot.id));
  const selected = (items: Ref[]) =>
    items.some((item) => chosen.includes(refKey(item)));
  /** Only some parts of a composite are selected. */
  const partly = (items: Ref[]) =>
    selected(items) && !items.every((item) => chosen.includes(refKey(item)));
  const proposed = (items: Ref[]) => kindOf(items, kinds);
  const isFading = useContext(Fading);
  const isTogether = useContext(Together);
  const exchanges = useContext(Exchanges);
  const changed = useContext(Changed);
  const change = isBus && !isDrafted ? changed?.(element) : null;
  const color = change?.color ?? palette().uncompared;
  const colored = changed && !isDrafted ? { background: css(color), color: isLight(color) ? "var(--on-light)" : undefined } : undefined;
  const exchangeOf = (elements: Element[]) =>
    onlyComposite(elements) ? (exchanges.get(elements[0]!.name) ?? []) : [];
  /** The selection keeps its colours, and so does what the agent proposes. */
  const faded = (items: Ref[]) =>
    isFading &&
    !selected(isTogether ? [...own, ...items] : items) &&
    !items.some((item) => kinds.has(refKey(item)));
  const size = asStyle({ width: WIDTH, height: height(assets), "--height": `${height(assets)}px` });

  return (
    <div
      className="bus-card"
      style={size}
      data-composite={!isBus}
      data-proposed={proposed(own)}
      data-selected={far && chosen[0] !== ""}
      data-drafted={far && isDrafted}
      data-faded={faded(all)}
    >
      <Handle id="in" type="target" position={Position.Top} isConnectable={isBus} />
      {far ? (
        <div className="far-name" style={changed && !isDrafted ? asStyle({ "--fill": css(color), "--text": isLight(color) ? "var(--on-light)" : "#fff" }) : undefined}>{element.name}</div>
      ) : (
        <>
          <div
            className="busbar"
            title={change?.text ?? (element.kind && `${element.kind}. Double-click to show its parts`)}
            style={colored}
            data-selected={selected(own)}
            data-partly={partly(own)}
            data-drafted={isDrafted}
            data-proposed={proposed(own)}
            data-faded={faded(own)}
          >
            {!isBus && <TypeDot type={element.type} symbol />}
            {element.name}
          </div>
          {shown(assets).map(({ type, items, elements, text }) => (
            <button
              data-agent="select look_at.open_composites delete_components"
              key={type + elements[0]!.name}
              title={
                onlyComposite(elements)
                  ? [`${elements[0]!.kind}. Double-click to show its parts`, ...exchangeOf(elements).map(inWords)].join("\n")
                  : undefined
              }
              className="asset nodrag"
              data-selected={selected(items)}
              data-partly={elements.length === 1 && partly(items)}
              data-proposed={proposed(items)}
              data-faded={faded(items)}
              onClick={(e) => {
                e.stopPropagation();
                pickDrawn(elements, e.ctrlKey || e.metaKey, isBus ? own[0] : undefined);
              }}
              onContextMenu={(e) => {
                e.stopPropagation();
                openMenuOf(elements, e);
              }}
              onKeyDown={(e) => onKeyOf(elements, e)}
              onDoubleClick={(e) => {
                e.stopPropagation();
                openParts(elements);
              }}
            >
              <TypeDot type={type} symbol of={elements} /> <span className="name">{text}</span>
              {exchangeOf(elements).map((exchange) => (
                <small key={exchange.bus}>{signed(exchange)}</small>
              ))}
            </button>
          ))}
        </>
      )}
      <Handle id="out" type="source" position={Position.Bottom} isConnectable={isBus} />
    </div>
  );
}

/** Around the buses of a composite that is open. */
function FrameCard({ data: { frame, kinds } }: NodeProps<FrameNode>) {
  const { name, kind, items } = frame.element;
  const isFading = useContext(Fading);
  const chosen = useStore((s) => {
    const keys = keysOf(s.session!.selection);
    return items.filter((item) => keys.has(refKey(item))).length;
  });
  return (
    <div
      className="composite-frame"
      data-selected={chosen === items.length}
      data-faded={isFading && chosen === 0}
      data-proposed={kindOf(items, kinds)}
    >
      <header title={kind}>
        <TypeDot type="Composite" symbol /> <span>{name}</span>
        {frame.canFold && (
          <button
            data-agent="look_at.open_composites"
            className="quiet nodrag"
            title="Draw it as one element"
            aria-label={`Fold ${name}`}
            onClick={(e) => {
              e.stopPropagation();
              openComposite(name, false);
            }}
          >
            Fold
          </button>
        )}
      </header>
    </div>
  );
}

export const nodeTypes = { bus: BusCard, frame: FrameCard };
