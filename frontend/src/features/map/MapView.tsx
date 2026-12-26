import type { PickingInfo } from "@deck.gl/core";
import { LineLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import { MapboxOverlay } from "@deck.gl/mapbox";
import type { Map as MapLibre } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { ACCENT, KIND_COLORS, TYPE_COLORS, branchColor, faded, type Rgb } from "../../core/colors";
import {
  CATALOGUE,
  connections,
  grouped,
  isAttached,
  isBranch,
  parallel,
  type Connection,
  type Group,
} from "../../core/catalogue";
import type { Item } from "../../core/generated";
import { busesOf, covers } from "../../core/look";
import { useRequest } from "../../core/opened";
import { keep, recall } from "../../core/kept";
import { useFlows, type Flow } from "../../core/moment";
import type { PanelProps } from "../../core/panels";
import { draftBuses, editDraft, pick } from "../../core/draft";
import { useDrawn } from "../../core/drawn";
import { SIGNS, refKey as key, type Kind } from "../../core/preview";
import { useStore } from "../../core/store";
import { createMap, lookAt } from "../../ui/basemap";
import { Tip } from "../../ui/Tip";
import {
  badgeOffset,
  declutter,
  dotRadius,
  outline,
  project,
  ringRadius,
  unproject,
  usualDistance,
  worldSize,
  type Place,
} from "./declutter";
import { amountOf, rateOf } from "../../core/units";
import { fading, layered } from "./fading";
import "./map.css";

const INK: Rgb = [44, 37, 33];
const WHITE: Rgb = [255, 255, 255];
const FONT = "Figtree Variable, system-ui, sans-serif";
const MOST_BADGES = 4;
const MOST_RINGS = 3;
/** What is visible is decided anew when the zoom has changed this much. */
const ZOOM_STEP = 0.25;
/** In pixels. */
const SHORTEST_ARROW = 36;

type Point = [number, number];
/** One bus, or all buses of a place if there are too many to draw. */
interface Bus extends Place {
  items: Item[];
  label: string;
  position: Point;
}
interface Badge extends Group {
  bus: Bus;
  shift: number;
  text: string;
}
interface Branch extends Connection {
  /** This one, and others that it covers. */
  items: Item[];
}
interface Drawn {
  buses: Bus[];
  /** The drawn bus of each bus. */
  byName: Map<string, Bus>;
  badges: Badge[];
  branches: Branch[];
  distance: number;
  unplaced: number;
}

const badgeText = ({ type, items }: Group) =>
  items.length > 1 ? `${CATALOGUE[type].symbol} ${items.length}` : CATALOGUE[type].symbol;
const badgeWidth = (text: string) => 14 + text.length * 8;

const placeOf = ({ values }: Item) => `${values.x ?? 0} ${values.y ?? 0}`;
/** A map needs degrees. Some networks have metres, or nothing. */
const isLocated = ({ values: { x, y } }: Item) =>
  (x !== undefined || y !== undefined) &&
  [x ?? 0, y ?? 0].every((value) => typeof value === "number") &&
  x !== null &&
  y !== null &&
  Math.abs(Number(x ?? 0)) <= 180 &&
  Math.abs(Number(y ?? 0)) <= 90;

function arrange(items: Item[]): Drawn {
  const all = items.filter((item) => item.type === "Bus");
  const located = all.filter(isLocated);
  const byName = new Map<string, Bus>();
  const buses: Bus[] = [];
  const add = (members: Item[], rank: number) => {
    const [first] = members as [Item];
    const label = members.length > 1 ? `${first.name} +${members.length - 1}` : first.name;
    const position: Point = [Number(first.values.x ?? 0), Number(first.values.y ?? 0)];
    const bus: Bus = {
      name: first.name,
      label,
      ...project(...position),
      rank,
      labelWidth: 8 + label.length * 7,
      badgesWidth: 0,
      items: members,
      position,
    };
    buses.push(bus);
    for (const { name } of members) byName.set(name, bus);
  };
  for (const members of Map.groupBy(located, placeOf).values())
    if (members.length > MOST_RINGS) add(members, 0);
    else members.forEach((item, rank) => add([item], rank));

  // A branch between two buses at the same place, like a transformer, has no length.
  const branches: Connection[] = [];
  const atBus = new Map<Bus, Set<Item>>(buses.map((bus) => [bus, new Set()]));
  for (const item of items)
    if (isAttached(item.type)) atBus.get(byName.get(String(item.values.bus))!)?.add(item);
  const degree = new Map<string, number>();
  for (const branch of items.filter((i) => isBranch(i.type)).flatMap(connections)) {
    const [from, to] = [byName.get(branch.from), byName.get(branch.to)];
    if (!from || !to) continue;
    for (const { name } of [from, to]) degree.set(name, (degree.get(name) ?? 0) + 1);
    if (from.position.join() !== to.position.join()) branches.push(branch);
    else atBus.get(from)!.add(branch.item);
  }

  const badges: Badge[] = [];
  for (const [bus, attached] of atBus)
    for (const group of grouped([...attached], MOST_BADGES)) {
      const text = badgeText(group);
      badges.push({ ...group, bus, text, shift: bus.badgesWidth });
      bus.badgesWidth += badgeWidth(text);
    }
  const siblings = parallel(branches);
  const importance = (bus: Bus) => degree.get(bus.name) ?? 0;
  buses.sort((a, b) => importance(b) - importance(a));
  return {
    buses,
    byName,
    badges,
    branches: branches.map((b) => ({ ...b, items: siblings(b).map(({ item }) => item) })),
    distance: usualDistance(buses),
    unplaced: all.length - located.length,
  };
}

const whole = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 0 });

function describe(
  items: Item[],
  flows: Map<string, Flow>,
  prices: Map<string, number | null>,
  byName: Map<string, Bus>,
) {
  const amountAt = (bus: unknown) =>
    amountOf(byName.get(String(bus))?.items.find(({ name }) => name === bus)?.values.unit);
  const lines = items.slice(0, 10).map((item) => {
    const parts = [`${item.type} ${item.name}`];
    const flow = isBranch(item.type) ? flows.get(item.name) : undefined;
    if (flow?.loading != null) parts.push(`${whole(flow.loading * 100)} % loaded`);
    if (flow?.power) parts.push(`${whole(Math.abs(flow.power))} ${rateOf(amountAt(item.values.bus0))}`);
    const price = item.type === "Bus" ? prices.get(item.name) : null;
    if (price != null) parts.push(`${price.toFixed(2)} per ${amountOf(item.values.unit)}`);
    return parts.join(", ");
  });
  if (items.length > lines.length) lines.push(`and ${items.length - lines.length} more`);
  return lines;
}

interface Arrow {
  item: Item;
  position: Point;
  angle: number;
}

/** One arrow in the middle of each branch that is long enough, in the direction of flow. */
function arrows({ branches, byName }: Drawn, flows: Map<string, Flow>, zoom: number): Arrow[] {
  return branches.flatMap(({ item, from, to }) => {
    const power = flows.get(item.name)?.power;
    if (!power) return [];
    const ends = [byName.get(from)!, byName.get(to)!] as const;
    const [a, b] = power > 0 ? ends : [ends[1], ends[0]];
    if (Math.hypot(b.x - a.x, b.y - a.y) * worldSize(zoom) < SHORTEST_ARROW) return [];
    const middle = unproject((a.x + b.x) / 2, (a.y + b.y) / 2);
    const angle = (Math.atan2(a.y - b.y, b.x - a.x) * 180) / Math.PI;
    return [{ item, position: middle, angle }];
  });
}

export default function MapView({ withResults = false }: PanelProps) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre>(null);
  const overlay = useRef<MapboxOverlay>(null);
  const fitted = useRef<number>(null);
  /** What is under the pointer, and where that is in the window. */
  const [hovered, setHovered] = useState<{ items: Item[]; x: number; y: number } | null>(null);
  const fit = useRef(() => {});
  const moved = useRef(false);
  const viewport = withResults ? "map with results" : "map";
  const [zoom, setZoom] = useState(4.5);
  const { items, kinds } = useDrawn(!withResults);
  const itemsOf = useStore((s) => s.itemsOf);
  const { flows, prices, moment } = useFlows(withResults);
  const selection = useStore((s) => s.session!.selection);
  const draft = useStore((s) => s.draft);
  const [pointer, setPointer] = useState<Point | null>(null);
  const drawn = useMemo(() => arrange(items), [items]);
  const drawnNow = useRef(drawn);
  drawnNow.current = drawn;

  useEffect(() => {
    // data-agent: look_at select
    const { map: view, remove } = createMap(container.current!, (from, to, event) => {
      // Shift and a box select all buses inside.
      const [a, b] = [view.unproject(from), view.unproject(to)];
      const inside = (value: number, one: number, other: number) =>
        value >= Math.min(one, other) && value <= Math.max(one, other);
      const buses = drawnNow.current.buses.filter(
        ({ position: [x, y] }) => inside(x, a.lng, b.lng) && inside(y, a.lat, b.lat),
      );
      pick(
        buses.flatMap((bus) => bus.items),
        event.ctrlKey || event.metaKey,
      );
    });
    // data-agent: select create_components
    const layers = new MapboxOverlay({
      layers: [],
      onClick: (info: PickingInfo<Bus | Badge | Branch>, event) => {
        const { ctrlKey, metaKey } = event.srcEvent as MouseEvent;
        const { object, coordinate } = info;
        if (!object && coordinate && useStore.getState().draft?.type === "Bus") {
          const [x, y] = coordinate.map((value) => value.toFixed(4)) as [string, string];
          return editDraft({ x, y });
        }
        const bus = object && "bus" in object ? object.bus.items[0] : undefined;
        pick(object?.items ?? [], ctrlKey || metaKey, bus);
      },
      onHover: ({ object, x, y, coordinate }: PickingInfo<Bus | Badge | Branch>) => {
        const { left, top } = container.current!.getBoundingClientRect();
        setHovered(object ? { items: object.items, x: left + x, y: top + y } : null);
        // Only while a line is drawn, because each change draws the map again.
        if (draftBuses(useStore.getState().draft).length === 1)
          setPointer((coordinate as Point | undefined) ?? null);
      },
    });
    view.addControl(layers);
    // Round down, so that everything fits until the next step.
    view.on("zoom", () => setZoom(Math.floor(view.getZoom() / ZOOM_STEP) * ZOOM_STEP));
    // Show the whole network in a panel of another size, unless the user has moved it.
    // The movement of a mouse wheel does not say where it comes from.
    view.on("wheel", () => {
      moved.current = true;
    });
    view.on("movestart", ({ originalEvent }) => {
      setHovered(null);
      if (originalEvent) moved.current = true;
    });
    view.on("moveend", () => {
      if (!moved.current) return;
      const { lng, lat } = view.getCenter();
      keep(viewport, fitted.current, { center: [lng, lat], zoom: view.getZoom() });
    });
    view.on("resize", () => {
      if (!moved.current) fit.current();
    });
    map.current = view;
    overlay.current = layers;
    fitted.current = null;
    return remove;
  }, []);

  // It may be gone after a change, or have another name.
  useEffect(() => setHovered(null), [drawn]);

  const radius = dotRadius(drawn.distance, zoom);
  const visible = useMemo(() => {
    const chosen = new Set(selection.map(key));
    const anyChosen = (items: Item[]) =>
      items.some((item) => chosen.has(key(item)) || kinds.has(key(item)));
    const withAsset = new Set(drawn.badges.filter((b) => anyChosen(b.items)).map((b) => b.bus));
    const isChosen = (bus: Bus) => anyChosen(bus.items) || withAsset.has(bus);
    const first = drawn.buses.filter(isChosen);
    const order = first.length
      ? [...first, ...drawn.buses.filter((bus) => !isChosen(bus))]
      : drawn.buses;
    return declutter(order, zoom, radius);
  }, [drawn, zoom, radius, selection, kinds]);

  useEffect(() => {
    const { buses, byName, badges, branches } = drawn;
    const drafted = draftBuses(draft);
    // While something new is drawn, only its own buses stand out.
    const chosen = new Set(
      drafted.length ? drafted.map((name) => `Bus/${name}`) : selection.map(key),
    );
    const selected = (item: Item) => chosen.has(key(item));
    const anySelected = ({ items }: { items: Item[] }) => items.some(selected);
    /** What the agent proposes for these. */
    const kindOf = (items: Item[]): Kind | undefined =>
      kinds.size ? items.map((item) => kinds.get(key(item))).find(Boolean) : undefined;
    /** With results, a bus stands for everything at it, as in the numbers below. */
    const stays = withResults ? covers(items, selection) : selected;
    const { isFading, isFaded, isNameFaded, isDotFaded } = fading(
      drawn,
      // While something new is drawn, all buses can be clicked.
      (item) => !draft && stays(item),
      (item) => kinds.has(key(item)),
      (bus) => visible.badges.has(bus.name),
    );
    /** What the colours depend on. */
    const stands = [selection, draft, kinds, drawn, visible];
    const placeAt = (bus: string) => byName.get(bus)!.position.join();
    const lines = isFading
      ? layered(
          branches,
          (b) => isFaded([b.item]),
          (b) => [placeAt(b.from), placeAt(b.to)],
        )
      : branches;
    const allArrows = moment ? arrows(drawn, flows, zoom) : [];
    const flowArrows = isFading
      ? layered(
          allArrows,
          (a) => isFaded([a.item]),
          (a) => [a.position.join(), ""],
        )
      : allArrows;
    const lineWidth = Math.max(1.25, radius / 2);
    /** A new branch fills its buses instead. */
    const isMarked = (bus: Bus) => !draft && anySelected(bus);
    const markedAt = new Map<string, number[]>();
    for (const bus of buses.filter(isMarked)) {
      const place = bus.position.join();
      markedAt.set(place, [...(markedAt.get(place) ?? []), bus.rank]);
    }
    const outlineOf = (bus: Bus) => {
      const inside = markedAt.get(bus.position.join())?.filter((rank) => rank < bus.rank).length;
      return outline(radius, bus.rank, isMarked(bus), inside ?? 0);
    };
    const ends = {
      widthUnits: "pixels" as const,
      getSourcePosition: (b: Connection) => byName.get(b.from)!.position,
      getTargetPosition: (b: Connection) => byName.get(b.to)!.position,
    };

    const [from, to] = drafted.map((name) => byName.get(name)?.position);
    const end = to ?? pointer;
    const newLine = draft && isBranch(draft.type) && from && end ? [{ from, to: end }] : [];
    const { x, y } = draft?.type === "Bus" ? draft.values : {};
    const newBus: Point[] = x && y ? [[Number(x), Number(y)]] : [];

    overlay.current?.setProps({
      layers: [
        // Below all else, so that it hides nothing. A proposal has its own halo.
        new ScatterplotLayer<Bus>({
          id: "selected-buses",
          data: buses.filter((b) => isMarked(b) && !kindOf(b.items)),
          radiusUnits: "pixels",
          getPosition: (b) => b.position,
          getRadius: (b) => outlineOf(b).halo,
          getFillColor: [...ACCENT, 70],
          updateTriggers: { getRadius: [selection, radius] },
        }),
        new LineLayer<Branch>({
          id: "proposed-lines",
          data: branches.filter((b) => kindOf([b.item])),
          ...ends,
          getColor: (b) => [...KIND_COLORS[kindOf([b.item])!], 110],
          getWidth: lineWidth * 2 + 8,
          updateTriggers: { getColor: [kinds] },
        }),
        new ScatterplotLayer<Bus>({
          id: "proposed-buses",
          data: buses.filter((b) => kindOf(b.items)),
          radiusUnits: "pixels",
          getPosition: (b) => b.position,
          getRadius: (b) => ringRadius(radius, b.rank) + 6,
          getFillColor: (b) => [...KIND_COLORS[kindOf(b.items)!], 130],
          updateTriggers: { getFillColor: [kinds], getRadius: radius },
        }),
        new LineLayer<Branch>({
          id: "lines",
          data: lines,
          pickable: true,
          ...ends,
          getColor: (b) =>
            faded(branchColor(b.item.type, flows.get(b.item.name)?.loading), isFaded([b.item])),
          getWidth: (b) => lineWidth * (selected(b.item) ? 1.75 : 1),
          // In a list, because deck.gl sees no difference between two maps.
          updateTriggers: { getColor: [flows, ...stands], getWidth: [selection, draft, lineWidth] },
        }),
        new LineLayer<{ from: Point; to: Point }>({
          id: "new-line",
          data: newLine,
          widthUnits: "pixels",
          getSourcePosition: (d) => d.from,
          getTargetPosition: (d) => d.to,
          getColor: [...ACCENT, 170],
          getWidth: 3,
        }),
        new ScatterplotLayer<Point>({
          id: "new-bus",
          data: newBus,
          radiusUnits: "pixels",
          lineWidthUnits: "pixels",
          stroked: true,
          getPosition: (d) => d,
          getRadius: radius + 3,
          getFillColor: [...ACCENT, 90],
          getLineColor: ACCENT,
          getLineWidth: 2,
        }),
        new TextLayer<Arrow>({
          id: "flows",
          data: flowArrows,
          getPosition: (a) => a.position,
          getAngle: (a) => a.angle,
          getText: () => ">",
          getSize: 13 + lineWidth * 2,
          getColor: (a) => faded(INK, isFaded([a.item])),
          updateTriggers: { getColor: stands },
          fontFamily: FONT,
          fontWeight: 900,
        }),
        new ScatterplotLayer<Bus>({
          id: "buses",
          // The largest ring is drawn first, so that all of them can be clicked.
          data: [...buses].sort((a, b) => b.rank - a.rank),
          pickable: true,
          radiusUnits: "pixels",
          lineWidthUnits: "pixels",
          stroked: true,
          getPosition: (b) => b.position,
          getRadius: (b) => outlineOf(b).radius + (draft && anySelected(b) ? 3 : 0),
          getFillColor: (b) =>
            faded(draft && anySelected(b) ? ACCENT : TYPE_COLORS.Bus, isDotFaded(b)),
          getLineColor: (b) => (isMarked(b) ? ACCENT : faded(WHITE, isDotFaded(b))),
          getLineWidth: (b) => outlineOf(b).width,
          updateTriggers: {
            getFillColor: stands,
            getLineColor: stands,
            getRadius: [selection, draft, radius],
            getLineWidth: [selection, draft, radius],
          },
        }),
        new TextLayer<Bus>({
          id: "names",
          data: buses.filter((b) => visible.labels.has(b.name)),
          getPosition: (b) => b.position,
          getText: (b) => {
            const kind = kindOf(b.items);
            return kind ? `${SIGNS[kind]} ${b.label}` : b.label;
          },
          getSize: 13,
          getColor: (b) => faded(INK, isNameFaded(b)),
          getPixelOffset: (b) => [0, visible.labels.get(b.name) ?? 0],
          characterSet: "auto",
          fontFamily: FONT,
          background: true,
          getBackgroundColor: (b) => faded(WHITE, isNameFaded(b), 215),
          backgroundPadding: [3, 1],
          updateTriggers: {
            getPixelOffset: visible,
            getText: [kinds],
            getColor: stands,
            getBackgroundColor: stands,
          },
        }),
        new TextLayer<Badge>({
          id: "assets",
          data: badges.filter((b) => visible.badges.has(b.bus.name)),
          pickable: true,
          getPosition: (b) => b.bus.position,
          getPixelOffset: (b) => {
            const [right, down] = badgeOffset(radius, b.bus.rank);
            return [right + b.shift + badgeWidth(b.text) / 2, down];
          },
          getText: (b) => b.text,
          getSize: 12,
          getColor: (b) => faded(WHITE, isFaded(b.items)),
          characterSet: "auto",
          fontFamily: FONT,
          fontWeight: 700,
          background: true,
          backgroundPadding: [5, 2],
          getBackgroundColor: (b) => faded(TYPE_COLORS[b.type], isFaded(b.items)),
          getBorderColor: (b) => {
            const kind = kindOf(b.items);
            return faded(kind ? KIND_COLORS[kind] : WHITE, isFaded(b.items));
          },
          getBorderWidth: (b) => (kindOf(b.items) ? 3 : 1),
          updateTriggers: {
            getColor: stands,
            getBackgroundColor: stands,
            getBorderColor: stands,
            getBorderWidth: [kinds],
            getPixelOffset: radius,
          },
        }),
      ],
    });
  }, [drawn, items, withResults, kinds, flows, moment, selection, visible, radius, zoom, draft, pointer]);

  useEffect(() => {
    const points = drawn.buses.map((bus) => bus.position);
    if (points.length === 0) fitted.current = null;
    if (points.length === 0) return;
    const range = (values: number[], low: number, high: number) => [
      Math.max(low, values.reduce((a, b) => Math.min(a, b))),
      Math.min(high, values.reduce((a, b) => Math.max(a, b))),
    ];
    const [west, east] = range(points.map((p) => p[0]), -Infinity, Infinity);
    const [south, north] = range(points.map((p) => p[1]), -85, 85);
    fit.current = () =>
      map.current?.fitBounds([west!, south!, east!, north!], {
        padding: { top: 60, bottom: 60, left: 90, right: 90 },
        maxZoom: 9,
        animate: false,
      });
    if (fitted.current === itemsOf) return;
    fitted.current = itemsOf;
    const before = recall<{ center: Point; zoom: number }>(viewport, itemsOf);
    moved.current = before !== undefined;
    if (before) map.current?.jumpTo(before);
    else fit.current();
  }, [drawn, itemsOf]);

  useRequest(
    "look_at",
    ({ components, zoom }) => {
      const buses = busesOf(items, components ?? []).flatMap((name) => drawn.byName.get(name) ?? []);
      moved.current = Boolean(components?.length || zoom);
      if (!moved.current) return fit.current();
      lookAt(map.current!, buses.map(({ position }) => position), zoom);
    },
    { accepts: ({ drawing }) => !drawing || drawing === "map" },
  );

  const only = selection.length === 1 ? selection[0]! : null;
  useEffect(() => {
    // Bring a component into view that was selected elsewhere.
    if (!only || !map.current) return;
    const bus =
      (only.type === "Bus" && drawn.byName.get(only.name)) ||
      drawn.badges.find((b) => b.items.some((item) => key(item) === key(only)))?.bus ||
      drawn.byName.get(drawn.branches.find((b) => key(b.item) === key(only))?.from ?? "");
    if (bus && !map.current.getBounds().contains(bus.position))
      map.current.panTo(bus.position, { duration: 300 });
  }, [only?.type, only?.name]);

  return (
    <section className="view" aria-label="Map" data-drawing={draft !== null}>
      <div ref={container} className="map" onPointerLeave={() => setHovered(null)} />
      {hovered && (
        <Tip x={hovered.x} y={hovered.y}>
          {describe(hovered.items, flows, prices, drawn.byName).map((line) => (
            <div key={line}>{line}</div>
          ))}
        </Tip>
      )}
      {drawn.unplaced > 0 && (
        <p className="unplaced">
          {drawn.buses.length === 0
            ? "The buses have no coordinates in degrees. Set x and y to see them here."
            : `Not shown, because x and y are not in degrees: ${drawn.unplaced} of the buses.`}
        </p>
      )}
    </section>
  );
}
