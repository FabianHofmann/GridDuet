import type { Map as MapLibre } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { connections, isBranch } from "../../../core/catalogue";
import { css, scaleColor, visible } from "../../../core/colors";
import type { Analysis } from "../../../core/generated";
import { busesOf } from "../../../core/look";
import { useRequest } from "../../../core/opened";
import { useStore } from "../../../core/store";
import { Ramp } from "../../../ui/Ramp";
import { createMap, lookAt } from "../../../ui/basemap";
import { loading } from "../useResult";
import { useTogether, type Box } from "./beside";
import { extent, number, scaleOf, show, slice, slices } from "./numbers";
import type { IsMarked, OnPick, OnTip } from "./parts";
import { nameOf } from "./sides";

const LARGEST = 34;
const SMALLEST = 2.5;
const PLAIN = 9;
/** The width of the line with the largest value. */
const WIDEST = 9;

type Position = [number, number];
const isDegrees = ([x, y]: Position) => Math.abs(x) <= 180 && Math.abs(y) <= 85;

/** What has no place is often at zero, such as the atmosphere. There, it would shrink the rest. */
const FAR = 15;
export function isLost([x, y]: Position, all: Position[]) {
  return !x && !y && all.some(([a, b]) => a || b) && all.every(([a, b]) => (!a && !b) || Math.hypot(a, b) > FAR);
}

interface Props {
  data: Analysis;
  /** Lines connect buses, but not whole regions. */
  withLines: boolean;
  /** Part of a page, which scrolls, and of which a file can be made. */
  isFixed: boolean;
  focus: string | null;
  isMarked: IsMarked;
  onPick: OnPick;
  onTip: OnTip;
}

/** A pie for each place, as large as its value. Means and ratios have a colour instead. */
export default function PieMap({ data, withLines, isFixed, focus, isMarked, onPick, onTip }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const drawing = useRef<SVGGElement>(null);
  const map = useRef<MapLibre>(null);
  /** Lets a file wait until the map has drawn another area. */
  const redrawn = useRef<() => void>(null);
  /** Changes when the map has come to rest, to draw everything in its new place. */
  const [rest, setRest] = useState(0);
  const items = useStore((s) => s.items);

  const [places, lost] = useMemo(() => {
    const known = data.groups.filter(({ place }) => place && isDegrees(place as Position));
    const all = known.map(({ place }) => place as Position);
    const found = known.filter(({ place }) => !isLost(place as Position, all));
    // Sums at the same place are one pie, such as those of all buses of a region. Means cannot be added.
    const together = data.is_sum
      ? [...Map.groupBy(found, ({ place }) => place!.join()).values()]
      : found.map((group) => [group]);
    const spots = together.map((groups) => {
      const values = data.parts.map((_, i) => groups.reduce((sum, group) => sum + extent(group.values[i]), 0));
      // The shortest name is that of the place itself.
      groups.sort(({ label: a }, { label: b }) => a.length - b.length || (a < b ? -1 : 1));
      return {
        keys: groups.map(({ key }) => key),
        label: groups.length > 1 ? `${groups[0]!.label} and ${groups.length - 1} more at this place` : groups[0]!.label,
        place: groups[0]!.place as Position,
        total: number(groups[0]!.total),
        values,
        ...slices(values),
      };
    });
    // A label of technologies alone, such as a kind of store, has no buses and so no place.
    const nowhere = data.groups.filter(({ key, place, total }) => key && !key.startsWith("\0") && !place && number(total));
    const lost = [...known.filter((group) => !found.includes(group)), ...nowhere];
    return [spots, lost.map(({ label }) => label)] as const;
  }, [data]);
  const lines = useMemo(() => {
    if (!withLines || data.map_lines) return [];
    const buses = new Map(
      items
        .filter((item) => item.type === "Bus")
        .map(({ name, values }) => [name, [Number(values.x ?? 0), Number(values.y ?? 0)] as Position]),
    );
    const isZeroLost = isLost([0, 0], [...buses.values()]);
    const isThere = (end: Position | undefined) => end !== undefined && isDegrees(end) && !(isZeroLost && !end[0] && !end[1]);
    return items
      .filter((item) => isBranch(item.type))
      .flatMap(connections)
      .flatMap(({ from, to }) => {
        const ends = [buses.get(from), buses.get(to)];
        return ends.every(isThere) ? [ends as [Position, Position]] : [];
      });
  }, [items, withLines, data]);
  const flows = useMemo(
    () => {
      const known = data.map_lines?.lines ?? [];
      const all = known.flatMap(({ start, end }) => [start as Position, end as Position]);
      const zero = isLost([0, 0], all);
      return known.filter(({ start, end }) => [start as Position, end as Position].every((at) => isDegrees(at) && !(zero && !at[0] && !at[1])));
    },
    [data],
  );
  const isUnplaced =
    places.length === 0 || (places.length > 1 && places.every(({ place: [x, y] }) => !x && !y));

  useEffect(() => {
    // data-agent: look_at
    const { map: view, remove, drawn } = createMap(container.current!, undefined, isFixed);
    map.current = view;
    // A file of the page waits for its background.
    const wait = () => {
      let isWaiting = isFixed;
      if (isWaiting) loading.count += 1;
      const settled = () => {
        if (isWaiting) loading.count -= 1;
        isWaiting = false;
      };
      view.once("remove", settled);
      return settled;
    };
    redrawn.current = () => {
      void view.once("idle", wait());
      view.triggerRepaint();
    };
    void drawn.then(wait());
    // While the map moves, the drawing moves with it as a whole, which is fast.
    let [origin, zoom] = [view.getCenter(), view.getZoom()];
    const settle = () => {
      [origin, zoom] = [view.getCenter(), view.getZoom()];
      drawing.current?.removeAttribute("transform");
      setRest((count) => count + 1);
    };
    view.on("move", () => {
      const { x, y } = view.project(origin);
      const { clientWidth, clientHeight } = view.getContainer();
      const scale = 2 ** (view.getZoom() - zoom);
      const shift = `translate(${x} ${y}) scale(${scale})`;
      const middle = `translate(${-clientWidth / 2} ${-clientHeight / 2})`;
      drawing.current?.setAttribute("transform", `${shift} ${middle}`);
    });
    view.on("moveend", settle);
    view.on("resize", settle);
    return () => {
      map.current = null;
      remove();
    };
  }, []);

  /** Means at the same place stand side by side, which takes room on the right. */
  const isShared = new Set(places.map(({ place }) => place.join())).size < places.length;
  const isPie = data.is_sum;
  const own = useMemo(() => {
    const totals = places.map(({ total }) => extent(total));
    return {
      circles: [data.metric, data.unit, data.currency, data.relative_to !== null].join(),
      low: totals.reduce((a, b) => Math.min(a, b), Infinity),
      high: totals.reduce((a, b) => Math.max(a, b), -Infinity),
      most: places.reduce((a, { size }) => Math.max(a, size), 0),
      count: places.length,
      lines: data.map_lines?.unit ?? "",
      widest: flows.reduce((most, { value }) => Math.max(most, Math.abs(extent(value))), 0),
      box:
        places.length === 0
          ? null
          : ([0, 1].map((axis) => {
              const all = places.map(({ place }) => place[axis]!);
              return [all.reduce((a, b) => Math.min(a, b)), all.reduce((a, b) => Math.max(a, b))];
            }) as Box),
    };
  }, [places, flows, data]);
  const { low, high, count, box: area, ...largestOf } = useTogether(own);
  const [most, widest] = [largestOf.most || 1, largestOf.widest || 1];
  const outline = JSON.stringify(area);
  useEffect(() => {
    const box = JSON.parse(outline) as [Position, Position] | null;
    if (!box) return;
    const [[west, east], [south, north]] = box;
    // The scale is at the bottom.
    const bottom = Math.min(170, container.current!.clientHeight / 3.5);
    const edge = isFixed ? LARGEST + 4 : 60;
    const padding = { top: edge, bottom, left: edge, right: isShared ? 150 : edge };
    map.current?.fitBounds([west, south, east, north], { padding, maxZoom: 8, animate: false });
    redrawn.current?.();
  }, [outline, isShared]);

  useRequest(
    "look_at",
    ({ components, zoom }) => {
      const names = new Set(busesOf(items, components ?? []));
      const points = items
        .filter(({ type, name }) => type === "Bus" && names.has(name))
        .map(({ values }): Position => [Number(values.x ?? 0), Number(values.y ?? 0)])
        .filter(isDegrees);
      const all = components?.length || zoom ? points : places.map(({ place }) => place);
      if (map.current) lookAt(map.current, all, zoom);
    },
    { accepts: ({ drawing, carriers }) => !isFixed && !carriers && (!drawing || drawing === "map") },
  );

  const { factor, unit } = scaleOf(isPie ? [most] : [low, high], data);
  // Smaller if many places share the map.
  const box = container.current;
  const space = Math.sqrt(((box?.clientWidth || 600) * (box?.clientHeight || 500)) / Math.max(1, count));
  const largest = Math.max(14, Math.min(LARGEST, 0.35 * space));
  const plain = Math.max(5, Math.min(PLAIN, 0.2 * space));
  const shade = (value: number | null) =>
    value === null ? "#b9aea3" : css(scaleColor(high > low ? (value - low) / (high - low) : 0));

  const radiusOf = (size: number) =>
    isPie ? Math.max(SMALLEST, largest * Math.sqrt(size / most)) : plain;
  const ends = new Map<string, number>();
  const shifted = (place: Position, radius: number) => {
    const end = ends.get(place.join());
    const shift = end === undefined ? 0 : end + radius + 2;
    ends.set(place.join(), shift + radius);
    return shift;
  };

  const shapes = useMemo(() => {
    const view = map.current;
    if (!view) return null;
    const at = (place: Position) => view.project(place);
    const strokes = lines.map(([from, to]) => {
      const [a, b] = [at(from), at(to)];
      return `M${a.x.toFixed(1)} ${a.y.toFixed(1)}L${b.x.toFixed(1)} ${b.y.toFixed(1)}`;
    });
    return {
      strokes: strokes.join(""),
      flows: flows.map((flow) => ({ ...flow, from: at(flow.start as Position), to: at(flow.end as Position) })),
      // Small ones are drawn last, so that they stay visible.
      spots: [...places]
        .sort((a, b) => b.size - a.size)
        .map((place) => ({ ...place, at: at(place.place) })),
    };
  }, [places, lines, flows, rest]);
  const flowScale = scaleOf([widest], { unit: data.map_lines?.unit ?? "MW" });
  // Of a difference of capacities, some are smaller.
  const hasLess = flows.some(({ value }) => extent(value) < 0);

  return (
    <div className="pie-map">
      <div ref={container} className="map" />
      <svg aria-label={`${data.label} on the map`} role="group">
        <g ref={drawing}>
          <path className="grid-lines" d={shapes?.strokes} />
          {shapes?.flows.map(({ label, color, value, from, to }) => {
            const width = Math.max(0.4, (WIDEST * Math.abs(extent(value))) / widest);
            return (
              <g
                key={label}
                className="flow"
                data-less={extent(value) < 0}
                style={{ color: visible(color) }}
                onPointerMove={(e) => onTip(e, { title: label, rows: [{ color, label: "Between them", value: `${show(number(value), flowScale.factor)} ${flowScale.unit}` }] })}
                onPointerLeave={() => onTip(null)}
              >
                <line x1={from.x} y1={from.y} x2={to.x} y2={to.y} strokeWidth={width} />
                {label.includes("→") && width > 1 && <Arrow from={from} to={to} size={width + 3} />}
              </g>
            );
          })}
          {!isUnplaced &&
            shapes?.spots.map(({ keys, label, place, at, size, slices, values, total }) => {
              const radius = radiusOf(size);
              const rows = isPie
                ? slices
                    .map(({ part }) => ({ ...data.parts[part]!, amount: values[part]! }))
                    .sort((a, b) => Math.abs(b.amount) - Math.abs(a.amount))
                    .map(({ amount, ...part }) => ({
                      color: part.color,
                      label: nameOf(part),
                      value: `${show(amount, factor)} ${unit}`,
                    }))
                : [{ color: shade(total), label: data.label, value: `${show(total, factor)} ${unit}` }];
              return (
                <g
                  data-agent="find_result_components select"
                  key={keys[0]}
                  className="spot"
                  transform={`translate(${at.x + shifted(place, radius)} ${at.y})`}
                  role="button"
                  tabIndex={0}
                  aria-label={label}
                  aria-pressed={keys.every((key) => isMarked(key, null))}
                  onPointerMove={(e) => onTip(e, { title: label, rows })}
                  onPointerLeave={() => onTip(null)}
                  onClick={(e) => onPick(keys, null, e.ctrlKey || e.metaKey)}
                  onKeyDown={(e) => {
                    if (e.key !== "Enter" && e.key !== " ") return;
                    e.preventDefault();
                    onPick(keys, null, e.ctrlKey || e.metaKey);
                  }}
                >
                  {/* Easy to hit, also if the pie is tiny. */}
                  <circle r={Math.max(radius, 8)} className="target" />
                  {isPie ? (
                    slices.map(({ part, from, to }) => (
                      <path
                        key={part}
                        d={slice(radius, from, to)}
                        fill={visible(data.parts[part]!.color)}
                        data-dimmed={focus !== null && focus !== data.parts[part]!.key}
                      />
                    ))
                  ) : (
                    <circle r={radius} fill={shade(total)} />
                  )}
                </g>
              );
            })}
        </g>
      </svg>
      {isUnplaced && data.groups.length > 0 && (
        <p className="unplaced-note">
          The buses have no coordinates in degrees, so there is no map of them.
        </p>
      )}
      {!isUnplaced && lost.length > 0 && (
        <p className="unplaced-note">Not on the map, without a place: {lost.length > 3 ? `${lost.slice(0, 2).join(", ")} and ${lost.length - 2} more` : lost.join(", ")}</p>
      )}
      {!isUnplaced && (
        <p className="map-scale">
          {flows.length > 0 && (
            <>
              <svg width={30} height={WIDEST} aria-hidden>
                <line x1={0} x2={30} y1={WIDEST / 2} y2={WIDEST / 2} stroke={visible(flows[0]!.color)} strokeWidth={WIDEST} />
              </svg>
              {show(widest, flowScale.factor)} {flowScale.unit}
              {hasLess && ", dashed: less"}
            </>
          )}
          {isPie ? (
            <>
              <svg width={2 * largest + 2} height={2 * largest + 2} aria-hidden>
                <circle cx={largest + 1} cy={largest + 1} r={largest} />
              </svg>
              {show(most, factor)} {unit}
            </>
          ) : (
            <>
              {show(low, factor)} <Ramp /> {show(high, factor)} {unit}
            </>
          )}
        </p>
      )}
    </div>
  );
}

/** The way a flow goes, in the middle of its line. */
function Arrow({ from, to, size }: { from: { x: number; y: number }; to: { x: number; y: number }; size: number }) {
  const angle = (Math.atan2(to.y - from.y, to.x - from.x) * 180) / Math.PI;
  return <path d={`M${-size} ${-size}L${size} 0L${-size} ${size}Z`} transform={`translate(${(from.x + to.x) / 2} ${(from.y + to.y) / 2}) rotate(${angle})`} />;
}
