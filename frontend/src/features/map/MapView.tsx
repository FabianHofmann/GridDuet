import type { PickingInfo } from "@deck.gl/core";
import { LineLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import { MapboxOverlay } from "@deck.gl/mapbox";
import type { Map as MapLibre } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { ACCENT, KIND_COLORS, TYPE_COLORS, branchColor, faded, type Rgb } from "../../core/colors";
import { grouped, isBranch, markOf, parallel, type Connection, type Element, type Group } from "../../core/catalogue";
import type { Exchange, Item } from "../../core/generated";
import { busesOf, covers } from "../../core/look";
import { useRequest } from "../../core/opened";
import { keep, recall } from "../../core/kept";
import { useFlows, type Flow } from "../../core/moment";
import type { PanelProps } from "../../core/panels";
import { draftBuses, editDraft, pickDrawn } from "../../core/draft";
import { openComposite, useDrawn } from "../../core/drawn";
import { SIGNS, refKey as key } from "../../core/preview";
import { kindOf as sharedKind, type Sketch } from "../../core/sketch";
import { useStore } from "../../core/store";
import { createMap, lookAt } from "../../ui/basemap";
import { inWords } from "../../ui/exchange";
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
/**
 * One bus, or all buses of a place if there are too many to draw. A composite between two
 * places has a dot like a bus, too, half way between them.
 */
interface Bus extends Place {
  type: Element["type"];
  elements: Element[];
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
  elements: Element[];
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

const badgeText = ({ type, elements }: Group) =>
  elements.length > 1 ? `${markOf(type).symbol} ${elements.length}` : markOf(type).symbol;
const badgeWidth = (text: string) => 14 + text.length * 8;

/** A map needs degrees. Some networks have metres, or nothing. */
const isLocated = ({ values: { x, y } }: Item) =>
  (x !== undefined || y !== undefined) &&
  [x ?? 0, y ?? 0].every((value) => typeof value === "number") &&
  x !== null &&
  y !== null &&
  Math.abs(Number(x ?? 0)) <= 180 &&
  Math.abs(Number(y ?? 0)) <= 90;
const pointOf = ({ values }: Item): Point => [Number(values.x ?? 0), Number(values.y ?? 0)];
const mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;

/** Where the composites are that have a spot of their own, and those that share one place with a bus. */
function locate({ spots }: Sketch, points: Map<string, Point>) {
  const between = new Map<string, Point>();
  const beside = new Map<string, string>();
  const composites = spots.filter(({ element }) => element.type === "Composite");
  for (const { id, around, element } of composites) {
    const known = around.filter((other) => points.has(other));
    const places = [...new Map(known.map((other) => [points.get(other)!.join(), points.get(other)!])).values()];
    const inside = element.items.find((item) => item.type === "Bus" && isLocated(item));
    if (places.length === 1) beside.set(id, known[0]!);
    else if (places.length > 1) between.set(id, [mean(places.map(([x]) => x)), mean(places.map(([, y]) => y))]);
    else if (inside) between.set(id, pointOf(inside));
  }
  return { between, beside };
}

function arrange(drawing: Sketch): Drawn {
  const { spots, at, links } = drawing;
  const all = spots.filter(({ element }) => element.type === "Bus");
  const located = all.filter(({ element }) => isLocated(element.items[0]!));
  const points = new Map(located.map(({ id, element }) => [id, pointOf(element.items[0]!)]));
  const { between, beside } = locate(drawing, points);
  const byName = new Map<string, Bus>();
  const buses: Bus[] = [];
  const add = (members: Sketch["spots"], rank: number, position: Point) => {
    const [first] = members as [Sketch["spots"][number]];
    const { name, type } = first.element;
    const label = members.length > 1 ? `${name} +${members.length - 1}` : name;
    const bus: Bus = {
      name: first.id,
      type,
      label,
      ...project(...position),
      rank,
      labelWidth: 8 + label.length * 7,
      badgesWidth: 0,
      elements: members.map(({ element }) => element),
      items: members.flatMap(({ element }) => element.items),
      position,
    };
    buses.push(bus);
    for (const { id } of members) byName.set(id, bus);
  };
  const placed = [...located, ...spots.filter(({ id }) => between.has(id))];
  const pointAt = (id: string) => points.get(id) ?? between.get(id)!;
  for (const members of Map.groupBy(placed, ({ id }) => pointAt(id).join()).values()) {
    const position = pointAt(members[0]!.id);
    if (members.length > MOST_RINGS) add(members, 0, position);
    else members.forEach((spot, rank) => add([spot], rank, position));
  }

  const atBus = new Map<Bus, Set<Element>>(buses.map((bus) => [bus, new Set()]));
  for (const [id, host] of beside) byName.set(id, byName.get(host)!);
  for (const [id, elements] of at)
    for (const element of elements) atBus.get(byName.get(id)!)?.add(element);
  for (const { id, element } of spots)
    if (beside.has(id)) atBus.get(byName.get(id)!)!.add(element);
  // A branch between two buses at the same place, like a transformer, has no length.
  const branches: Connection[] = [];
  const degree = new Map<string, number>();
  for (const branch of links) {
    const [from, to] = [byName.get(branch.from), byName.get(branch.to)];
    const isBeside =
      branch.element.type === "Composite" && (beside.has(branch.from) || beside.has(branch.to));
    if (!from || !to || isBeside) continue;
    for (const { name } of [from, to]) degree.set(name, (degree.get(name) ?? 0) + 1);
    if (from.position.join() !== to.position.join()) branches.push(branch);
    else atBus.get(from)!.add(branch.element);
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
    branches: branches.map((b) => {
      const elements = siblings(b).map(({ element }) => element);
      return { ...b, elements, items: elements.flatMap(({ items }) => items) };
    }),
    distance: usualDistance(buses),
    unplaced: all.length - located.length,
  };
}

const whole = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 0 });

function describe(
  elements: Element[],
  flows: Map<string, Flow>,
  prices: Map<string, number | null>,
  exchanges: Map<string, Exchange[]>,
  byName: Map<string, Bus>,
) {
  const amountAt = (bus: unknown) =>
    amountOf(byName.get(String(bus))?.items.find(({ name }) => name === bus)?.values.unit);
  const lines = elements.slice(0, 10).map(({ name, kind, items: [item] }) => {
    if (kind !== undefined)
      return [`${kind} ${name}`, ...(exchanges.get(name) ?? []).map(inWords)].join(", ");
    if (!item) return name;
    const parts = [`${item.type} ${item.name}`];
    const flow = isBranch(item.type) ? flows.get(item.name) : undefined;
    if (flow?.loading != null) parts.push(`${whole(flow.loading * 100)} % loaded`);
    if (flow?.power) parts.push(`${whole(Math.abs(flow.power))} ${rateOf(amountAt(item.values.bus0))}`);
    const price = item.type === "Bus" ? prices.get(item.name) : null;
    if (price != null) parts.push(`${price.toFixed(2)} per ${amountOf(item.values.unit)}`);
    return parts.join(", ");
  });
  if (elements.length > lines.length) lines.push(`and ${elements.length - lines.length} more`);
  return lines;
}

interface Arrow {
  element: Element;
  position: Point;
  angle: number;
}

/** One arrow in the middle of each branch that is long enough, in the direction of flow. */
function arrows({ branches, byName }: Drawn, flows: Map<string, Flow>, zoom: number): Arrow[] {
  return branches.flatMap(({ element, from, to }) => {
    const power = flows.get(element.name)?.power;
    if (!power) return [];
    const ends = [byName.get(from)!, byName.get(to)!] as const;
    const [a, b] = power > 0 ? ends : [ends[1], ends[0]];
    if (Math.hypot(b.x - a.x, b.y - a.y) * worldSize(zoom) < SHORTEST_ARROW) return [];
    const middle = unproject((a.x + b.x) / 2, (a.y + b.y) / 2);
    const angle = (Math.atan2(a.y - b.y, b.x - a.x) * 180) / Math.PI;
    return [{ element, position: middle, angle }];
  });
}

export default function MapView({ withResults = false }: PanelProps) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre>(null);
  const overlay = useRef<MapboxOverlay>(null);
  const fitted = useRef<number>(null);
  /** What is under the pointer, and where that is in the window. */
  const [hovered, setHovered] = useState<{ elements: Element[]; x: number; y: number } | null>(null);
  const fit = useRef(() => {});
  const moved = useRef(false);
  const viewport = withResults ? "map with results" : "map";
  const [zoom, setZoom] = useState(4.5);
  const { drawing, kinds } = useDrawn(!withResults);
  const { items } = drawing;
  const itemsOf = useStore((s) => s.itemsOf);
  const { flows, prices, exchanges, moment } = useFlows(withResults);
  const selection = useStore((s) => s.session!.selection);
  const draft = useStore((s) => s.draft);
  const [pointer, setPointer] = useState<Point | null>(null);
  const drawn = useMemo(() => arrange(drawing), [drawing]);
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
      pickDrawn(
        buses.flatMap((bus) => bus.elements),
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
        const host = object && "bus" in object ? object.bus.elements[0] : undefined;
        const bus = host?.type === "Bus" ? host.items[0] : undefined;
        pickDrawn(object?.elements ?? [], ctrlKey || metaKey, bus);
      },
      onHover: ({ object, x, y, coordinate }: PickingInfo<Bus | Badge | Branch>) => {
        const { left, top } = container.current!.getBoundingClientRect();
        setHovered(object ? { elements: object.elements, x: left + x, y: top + y } : null);
        // Only while a line is drawn, because each change draws the map again.
        if (draftBuses(useStore.getState().draft).length === 1)
          setPointer((coordinate as Point | undefined) ?? null);
      },
    });
    view.addControl(layers);
    // data-agent: look_at.open_composites
    view.on("dblclick", (event) => {
      const { object } = layers.pickObject({ ...event.point, radius: 2 }) ?? {};
      const [only, ...others] = (object as Bus | Badge | Branch | undefined)?.elements ?? [];
      if (only?.type !== "Composite" || others.length > 0) return;
      // Instead of zooming in.
      event.preventDefault();
      openComposite(only.name, true);
    });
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
    const kindOf = (items: Item[]) => sharedKind(items, kinds);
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
          (b) => isFaded(b.element.items),
          (b) => [placeAt(b.from), placeAt(b.to)],
        )
      : branches;
    const allArrows = moment ? arrows(drawn, flows, zoom) : [];
    const flowArrows = isFading
      ? layered(
          allArrows,
          (a) => isFaded(a.element.items),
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
          data: branches.filter((b) => kindOf(b.element.items)),
          ...ends,
          getColor: (b) => [...KIND_COLORS[kindOf(b.element.items)!], 110],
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
            faded(branchColor(b.element.type, flows.get(b.element.name)?.loading), isFaded(b.element.items)),
          getWidth: (b) => lineWidth * (anySelected(b.element) ? 1.75 : 1),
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
          getColor: (a) => faded(INK, isFaded(a.element.items)),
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
            faded(draft && anySelected(b) ? ACCENT : TYPE_COLORS[b.type], isDotFaded(b)),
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
      const buses = busesOf(items, components ?? []).flatMap(
        (name) => drawn.byName.get(drawing.spotOf(name) ?? "") ?? [],
      );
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
      (only.type === "Bus" && drawn.byName.get(drawing.spotOf(only.name) ?? "")) ||
      drawn.badges.find((b) => b.items.some((item) => key(item) === key(only)))?.bus ||
      drawn.byName.get(drawn.branches.find((b) => b.items.some((item) => key(item) === key(only)))?.from ?? "");
    if (bus && !map.current.getBounds().contains(bus.position))
      map.current.panTo(bus.position, { duration: 300 });
  }, [only?.type, only?.name]);

  return (
    <section className="view" aria-label="Map" data-drawing={draft !== null}>
      <div ref={container} className="map" onPointerLeave={() => setHovered(null)} />
      {hovered && (
        <Tip x={hovered.x} y={hovered.y}>
          {describe(hovered.elements, flows, prices, exchanges, drawn.byName).map((line) => (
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
