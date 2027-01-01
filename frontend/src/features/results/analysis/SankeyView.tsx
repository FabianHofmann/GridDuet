import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from "react";
import { visible } from "../../../core/colors";
import type { EnergyFlows, ShownCases } from "../../../core/generated";
import { isAmong, useMarks } from "../../../core/marks";
import { useResult } from "../useResult";
import type { ChartFilter } from "./AnalysisPanel";
import { number, scaleOf, show } from "./numbers";
import { NOTHING, Notes, OtherUnits, useEmpty, type OnTip } from "./parts";
import { layoutOf, linesOf, NODE_WIDTH } from "./sankey";
import type { Resolved } from "./state";

/** Beside the last nodes, for their names. */
const NAMES = 130;
/** The width of a character, and the height of a line and of a name with its amount. */
const [CHARACTER, LINE, TWO_LINES] = [6.3, 13, 24];
const [LEAST_WIDTH, LEAST_HEIGHT] = [360, 260];
/** In a report, where the page has no height of its own. */
const FIXED_HEIGHT = 420;
const EDGE = 8;

interface Props {
  setup: Resolved;
  filter: ChartFilter;
  cases: ShownCases;
  isFixed: boolean;
  onPick: (groups: Record<string, string[]>, add: boolean) => void;
  onTip: OnTip;
  onEmpty: (isEmpty: boolean) => void;
}

/** Where the energy comes from, which carriers it goes through, and where it ends. */
export function SankeyView({ setup, filter, cases, isFixed, onPick, onTip, onEmpty }: Props) {
  const { data, isCurrent } = useResult("get_energy_flows", {
    group_by: setup.groupBy,
    ...filter,
    ...(setup.most ? { most: setup.most } : {}),
    cases,
  });
  const isEmpty = data?.links.length === 0;
  useEmpty(Boolean(isEmpty && isCurrent), onEmpty);
  if (!data) return null;
  return (
    <div className="analysis-chart" data-waiting={!isCurrent}>
      <header>
        <h2>{data.label}</h2>
        <span className="muted">As wide as their amount. What storage takes and gives back cancels out</span>
        <Notes notes={data.notes} />
        <OtherUnits units={data.other_units} />
        {data.left_out > 0 && <span className="muted">“Other” sums up the {data.left_out} smallest technologies</span>}
      </header>
      {isEmpty ? <p className="muted">{!filter.components && NOTHING}</p> : <Diagram data={data} isFixed={isFixed} onPick={onPick} onTip={onTip} />}
    </div>
  );
}

function Diagram({ data, isFixed, onPick, onTip }: Pick<Props, "isFixed" | "onPick" | "onTip"> & { data: EnergyFlows }) {
  const box = useRef<HTMLDivElement>(null);
  const [[width, height], setSize] = useState([800, 420]);
  const [focus, setFocus] = useState<string | null>(null);
  const marks = useMarks();
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setSize([entry!.contentRect.width, entry!.contentRect.height]));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);
  const size = { width: Math.max(LEAST_WIDTH, width), height: isFixed ? FIXED_HEIGHT : Math.max(LEAST_HEIGHT, height) };
  const { nodes, links } = useMemo(() => layoutOf(data, size.width - NAMES, size.height - 2 * EDGE), [data, size.width, size.height]);
  const { factor, unit } = scaleOf(data.nodes.map(({ value }) => number(value)), data);
  const amount = (value: number) => `${show(value / factor)} ${unit}`;
  const byKey = new Map(nodes.map((node) => [node.key, node]));
  const isFaint = (...keys: string[]) => focus !== null && !keys.includes(focus);
  const near = new Set(links.flatMap(({ source, target }) => (source === focus ? [target] : target === focus ? [source] : [])));
  return (
    <div className="sankey" ref={box} data-fixed={isFixed}>
      <svg width={size.width} height={size.height} role="group" aria-label={data.label}>
        <g transform={`translate(0 ${EDGE})`}>
          {links.map(({ source, target, value, path }) => {
            const [from, to] = [byKey.get(source)!, byKey.get(target)!];
            return (
              <path
                key={`${source} ${target}`}
                className="sankey-link"
                role="img"
                aria-label={`${from.label} to ${to.label}: ${amount(value)}`}
                d={path}
                style={{ fill: visible(from.color) }}
                data-dimmed={isFaint(source, target)}
                onPointerMove={(e) => onTip(e, { title: `${from.label} to ${to.label}`, rows: [{ color: from.color, label: "", value: amount(value) }] })}
                onPointerLeave={() => onTip(null)}
              />
            );
          })}
          {nodes.map(({ key, label, color, value, groups, x, y, height: tall }) => {
            const pick = groups && ((e: MouseEvent | KeyboardEvent) => onPick(groups, e.ctrlKey || e.metaKey));
            return (
              <g
                data-agent="find_result_components select"
                key={key}
                className="sankey-node"
                role={pick ? "button" : "img"}
                tabIndex={pick ? 0 : undefined}
                aria-label={`${label}: ${amount(value)}`}
                aria-pressed={pick ? isAmong(marks, Object.entries(groups).map(([by, [name]]) => [by, name!])) : undefined}
                data-dimmed={isFaint(key, ...near)}
                onPointerEnter={() => setFocus(key)}
                onPointerMove={(e) => onTip(e, { title: label, rows: [{ color, label: "", value: amount(value) }] })}
                onPointerLeave={() => {
                  setFocus(null);
                  onTip(null);
                }}
                onClick={(e) => pick?.(e)}
                onKeyDown={(e) => e.key === "Enter" && pick?.(e)}
              >
                <rect x={x} y={y} width={NODE_WIDTH} height={tall} style={{ fill: visible(color) }} />
              </g>
            );
          })}
          {/* Above all nodes, so that none hides a name. */}
          {nodes.map(({ key, label, value, x, y, height: tall }) => {
            const left = x + NODE_WIDTH + 5;
            const at = y + tall / 2;
            // Up to the next node at this height.
            const next = Math.min(size.width, ...nodes.filter((node) => node.x > x && node.y < at + TWO_LINES / 2 && node.y + node.height > at - TWO_LINES / 2).map((node) => node.x));
            const room = Math.floor((next - left - 2) / CHARACTER);
            const isHigh = tall >= TWO_LINES;
            const names = linesOf(label, room, isHigh ? Math.floor(tall / LINE) - 1 : 1);
            const fits = label.length + amount(value).length + 1 <= room;
            return (
              <text key={key} className="sankey-name" aria-hidden x={left} y={at + (isHigh ? 11 - (LINE * (names.length + 1)) / 2 : 4)} data-dimmed={isFaint(key, ...near)}>
                {names.map((name, i) => (
                  <tspan key={i} className="sankey-label" x={left} dy={i && LINE}>{name}</tspan>
                ))}
                {isHigh ? <tspan x={left} dy={LINE}>{amount(value)}</tspan> : fits && <tspan> {amount(value)}</tspan>}
              </text>
            );
          })}
        </g>
      </svg>
    </div>
  );
}
