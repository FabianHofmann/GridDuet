import type { PickingInfo } from "@deck.gl/core";
import { GeoJsonLayer, LineLayer, PathLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import { MapboxOverlay } from "@deck.gl/mapbox";
import type { Map as MapLibre } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { useDrawnChanges } from "../../core/changes";
import { ACCENT, AREA_GRADIENT, BALANCE_GRADIENT, KIND_COLORS, TYPE_COLORS, UNCOMPARED, branchColor, faded, type Rgb } from "../../core/colors";
import { CATALOGUE, isBranch, type Element } from "../../core/catalogue";
import type { Exchange, Item } from "../../core/generated";
import { busesOf, covers } from "../../core/look";
import { useRequest } from "../../core/opened";
import { keep, recall } from "../../core/kept";
import { openMenu } from "../../core/menu";
import { useFlows, type Flow } from "../../core/moment";
import type { PanelProps } from "../../core/panels";
import { draftBuses, editDraft, pickDrawn } from "../../core/draft";
import { openComposite, useDrawn } from "../../core/drawn";
import { SIGNS, refKey as key } from "../../core/preview";
import { kindOf as sharedKind } from "../../core/sketch";
import type { Point } from "../../core/places";
import { useShapes } from "../../core/shapes";
import { chooseListed, useStore } from "../../core/store";
import { createMap, lookAt, paddingOf } from "../../ui/basemap";
import { inWords } from "../../ui/exchange";
import { Ramp } from "../../ui/Ramp";
import { useRoom } from "../../ui/room";
import { formatShort, readable, shortTime } from "../../ui/scale";
import { Tip } from "../../ui/Tip";
import {
  badgeOffset,
  clickRadius,
  declutter,
  dotRadius,
  outline,
  worldSize,
} from "./declutter";
import { areaAt, paint, priceOf, type Area } from "./areas";
import { arrange, badgeWidth, type Badge, type Branch, type Bus, type Drawn } from "./arrange";
import { amountOf, rateOf } from "../../core/units";
import { fading, layered } from "./fading";
import { middleOf, routesOf } from "./routes";
import { SiteCard, useSiteCard } from "./SiteCard";
import "./map.css";

const INK: Rgb = [44, 37, 33];
const WHITE: Rgb = [255, 255, 255];
const FONT = "Figtree Variable, system-ui, sans-serif";
/** What is visible is decided anew when the zoom has changed this much. */
const ZOOM_STEP = 0.25;
/** In pixels. */
const SHORTEST_ARROW = 36;
/** How far a click may be from a thin line, in pixels. */
const TOLERANCE = 4;

const whole = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 0 });

interface Description {
  name: string;
  /** What the results or a comparison say about it. */
  facts: string[];
}

function describe(
  elements: Element[],
  flows: Map<string, Flow>,
  prices: Map<string, number | null>,
  exchanges: Map<string, Exchange[]>,
  byName: Map<string, Bus>,
  changed: ReturnType<typeof useDrawnChanges>,
) {
  const amountAt = (bus: unknown) =>
    amountOf(byName.get(String(bus))?.items.find(({ name }) => name === bus)?.values.unit);
  const lines = elements.slice(0, 10).map(({ name, kind, items: [item] }): Description => {
    if (kind !== undefined)
      return { name: `${kind} ${name}`, facts: (exchanges.get(name) ?? []).map(inWords) };
    if (!item) return { name, facts: [] };
    const facts: string[] = [];
    const described = { name: `${item.type} ${item.name}`, facts };
    const change = changed?.(item);
    if (change) return { ...described, facts: [change.text] };
    const flow = isBranch(item.type) ? flows.get(item.name) : undefined;
    if (flow?.loading != null) facts.push(`${whole(flow.loading * 100)} % loaded`);
    if (flow?.power) facts.push(`${whole(Math.abs(flow.power))} ${rateOf(amountAt(item.values.bus0))}`);
    const price = item.type === "Bus" ? prices.get(item.name) : null;
    if (price != null) facts.push(`${price.toFixed(2)} per ${amountOf(item.values.unit)}`);
    return described;
  });
  if (elements.length > lines.length)
    lines.push({ name: `and ${elements.length - lines.length} more`, facts: [] });
  return lines;
}

/** A click on an area selects what it stands for. */
function pickArea({ shape: { label, group, components } }: Area, event: MouseEvent) {
  chooseListed(group ? { groups: [{ group, label }] } : { components }, event);
}

/** The event of the browser. The one that deck.gl hands on comes from the map and only wraps it. */
const mouseOf = ({ srcEvent }: { srcEvent: unknown }) =>
  (srcEvent as { originalEvent?: MouseEvent }).originalEvent ?? (srcEvent as MouseEvent);

/** Whether there is more at a place than its one dot, so that a list of it helps. */
function hasMore({ sites }: Drawn, place: string) {
  const [first, ...others] = sites.get(place) ?? [];
  return others.length > 0 || (first?.attached.length ?? 0) > 0;
}

/** What flows through a branch. A composite can have the name of one, but is none. */
const flowOf = ({ type, name }: Element, flows: Map<string, Flow>) =>
  type === "Composite" ? undefined : flows.get(name);

interface Arrow {
  element: Element;
  position: Point;
  angle: number;
}

/** One arrow in the middle of each branch that is long enough, in the direction of flow. */
function arrows({ branches }: Drawn, flows: Map<string, Flow>, zoom: number): Arrow[] {
  return branches.flatMap(({ element, path }) => {
    const power = flowOf(element, flows)?.power;
    const middle = power ? middleOf(path, SHORTEST_ARROW / worldSize(zoom)) : null;
    if (!power || !middle) return [];
    return [{ element, position: middle.position, angle: middle.angle + (power > 0 ? 0 : 180) }];
  });
}

export default function MapView({ withResults = false }: PanelProps) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre>(null);
  const overlay = useRef<MapboxOverlay>(null);
  const fitted = useRef<number>(null);
  /** What is under the pointer, and where that is in the window. */
  const [hovered, setHovered] = useState<{ elements: Element[]; area?: Area; x: number; y: number } | null>(null);
  /** Everything at the bus under the pointer, to click it more easily. */
  const card = useSiteCard();
  const fit = useRef(() => {});
  const moved = useRef(false);
  const room = useRoom(container);
  const padding = useRef(() => paddingOf(room, 0));
  padding.current = () => paddingOf(room, container.current?.clientHeight ?? 0);
  const viewport = withResults ? "map with results" : "map";
  const [zoom, setZoom] = useState(4.5);
  const { drawing, kinds } = useDrawn(!withResults);
  const { items } = drawing;
  const itemsOf = useStore((s) => s.itemsOf);
  const { flows, prices, exchanges, moment } = useFlows(withResults);
  const changed = useDrawnChanges(withResults);
  const selection = useStore((s) => s.session!.selection);
  const picked = useStore((s) => s.session!.selected_components);
  const pickedGroups = useStore((s) => s.session!.selected_groups);
  const draft = useStore((s) => s.draft);
  const [pointer, setPointer] = useState<Point | null>(null);
  const shapes = useShapes(withResults);
  const shownLayers = shapes?.layers.map(({ name }) => name).join("\n");
  const routes = useMemo(() => routesOf(shapes?.layers ?? []), [shapes?.found, shownLayers]);
  const drawn = useMemo(() => arrange(drawing, routes), [drawing, routes]);
  const drawnNow = useRef(drawn);
  drawnNow.current = drawn;
  const isPriceNow = moment !== null && shapes?.colors === "price";
  /** Without those that count something else, such as tonnes, as in the mean of the period. */
  const priceUnit = shapes?.found.unit;
  const allItems = useStore((s) => s.items);
  const pricesNow = useMemo(() => {
    const units = new Map(allItems.flatMap(({ type, name, values }) => (type === "Bus" ? [[name, values.unit]] : [])));
    return new Map([...prices].filter(([bus]) => `per ${amountOf(units.get(bus))}` === priceUnit));
  }, [prices, allItems, priceUnit]);
  const { areas, scale } = useMemo(() => {
    if (!shapes) return { areas: [], scale: null };
    const { found, layers, colors } = shapes;
    return paint(found.layers, layers, colors, isPriceNow ? (shape) => priceOf(shape, pricesNow) : undefined);
  }, [shapes?.found, shownLayers, isPriceNow && pricesNow]);
  const areasNow = useRef(areas);
  areasNow.current = areas;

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
      pickingRadius: TOLERANCE,
      onClick: (info: PickingInfo<Bus | Badge | Branch>, event) => {
        const { ctrlKey, metaKey } = mouseOf(event);
        const { object, coordinate } = info;
        // Also on top of something else, because buses can be close together or share a place.
        if (coordinate && useStore.getState().draft?.type === "Bus") {
          const [x, y] = coordinate.map((value) => value.toFixed(4)) as [string, string];
          return editDraft({ x, y });
        }
        const area = coordinate && !object && !useStore.getState().draft && areaAt(areasNow.current, coordinate as Point);
        if (area) return pickArea(area, mouseOf(event));
        const host = object && "bus" in object ? object.bus.elements[0] : undefined;
        const bus = host?.type === "Bus" ? host.items[0] : undefined;
        pickDrawn(object?.elements ?? [], ctrlKey || metaKey, bus);
      },
      onHover: ({ object, x, y, coordinate }: PickingInfo<Bus | Badge | Branch>, event) => {
        const { left, top } = container.current!.getBoundingClientRect();
        // While something new is drawn, a click on an area does nothing.
        const area = object || !coordinate || useStore.getState().draft ? undefined : areaAt(areasNow.current, coordinate as Point);
        view.getCanvas().style.cursor = object || area ? "pointer" : "";
        setHovered(object || area ? { elements: object?.elements ?? [], area, x: left + x, y: top + y } : null);
        const bus = object && ("bus" in object ? object.bus : "position" in object ? object : undefined);
        const place = bus?.position.join();
        const isPressed = mouseOf(event).buttons > 0;
        if (!bus || !place || isPressed || useStore.getState().draft || !hasMore(drawnNow.current, place))
          card.leave();
        else {
          const at = view.project(bus.position);
          card.point({ place, elements: object.elements, x: left + at.x, y: top + at.y });
        }
        // Only while a line is drawn, because each change draws the map again.
        if (draftBuses(useStore.getState().draft).length === 1)
          setPointer((coordinate as Point | undefined) ?? null);
      },
    });
    view.addControl(layers);
    // data-agent: look_at.open_composites
    view.on("dblclick", (event) => {
      const { object } = layers.pickObject({ ...event.point, radius: TOLERANCE }) ?? {};
      const [only, ...others] = (object as Bus | Badge | Branch | undefined)?.elements ?? [];
      if (only?.type !== "Composite" || others.length > 0) return;
      // Instead of zooming in.
      event.preventDefault();
      openComposite(only.name, true);
    });
    // data-agent: select step
    view.on("contextmenu", ({ point, originalEvent }) => {
      const { object } = layers.pickObject({ ...point, radius: TOLERANCE }) ?? {};
      const elements = (object as Bus | Badge | Branch | undefined)?.elements ?? [];
      openMenu(originalEvent, elements.flatMap(({ items }) => items), () => pickDrawn(elements, false));
      setHovered(null);
      card.close();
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
      card.close();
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
  useEffect(() => {
    setHovered(null);
    card.close();
  }, [drawn]);
  // While something new is drawn, a click gives it a bus.
  useEffect(() => {
    if (draft) card.close();
  }, [draft]);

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

  /** What fades, and the lines in the order to draw. Not again for each zoom or moment, because the
      routes of thousands of lines take a while. */
  const { isFading, isFaded, isNameFaded, isDotFaded: isUnderBadge, lines } = useMemo(() => {
    const chosen = new Set(selection.map(key));
    /** With results, a bus stands for everything at it, as in the numbers below. */
    const stays = withResults ? covers(items, selection) : (item: Item) => chosen.has(key(item));
    const found = fading(
      drawn,
      // While something new is drawn, all buses can be clicked.
      (item) => !draft && stays(item),
      (item) => kinds.has(key(item)),
    );
    const { branches } = drawn;
    const lines = found.isFading
      ? layered(branches, (b) => found.isFaded(b.element.items), (b) => b.way)
      : branches;
    return { ...found, lines };
  }, [drawn, items, withResults, selection, kinds, draft === null]);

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
    const isDotFaded = (bus: Bus) => isUnderBadge(bus, visible.badges.has(bus.name));
    /** What the colours depend on. */
    const stands = [selection, draft, kinds, drawn, visible];
    const allArrows = moment && !changed ? arrows(drawn, flows, zoom) : [];
    const flowArrows = isFading
      ? layered(
          allArrows,
          (a) => isFaded(a.element.items),
          (a) => a.position.join(),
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
    const along = {
      widthUnits: "pixels" as const,
      jointRounded: true,
      getPath: (b: Branch) => b.path,
    };

    const [from, to] = drafted.map((name) => byName.get(name)?.position);
    const end = to ?? pointer;
    const newLine = draft && isBranch(draft.type) && from && end ? [{ from, to: end }] : [];
    const { x, y } = draft?.type === "Bus" ? draft.values : {};
    const newBus: Point[] = x && y ? [[Number(x), Number(y)]] : [];

    const singles = new Set(picked.map(key));
    const isPicked = ({ shape: { label, group, components } }: Area) =>
      pickedGroups.some((one) => one.group === group && one.label === label) ||
      (components.length > 0 && components.every((ref) => singles.has(key(ref))));

    overlay.current?.setProps({
      layers: [
        new GeoJsonLayer({
          id: "areas",
          data: areas.filter(({ fill }) => fill) as never,
          stroked: false,
          getFillColor: (area) => (area as unknown as Area).fill!,
        }),
        // All of them above the colours, so that a zone does not hide the border of its country.
        new GeoJsonLayer({
          id: "borders",
          // Those that are selected last, and so on top.
          data: [...areas.filter((a) => !isPicked(a)), ...areas.filter(isPicked)] as never,
          filled: false,
          lineWidthUnits: "pixels",
          pointRadiusUnits: "pixels",
          getPointRadius: 4,
          getLineColor: (area) => {
            const own = area as unknown as Area;
            return isPicked(own) ? ACCENT : [...own.border, 200];
          },
          getLineWidth: (area) => (isPicked(area as unknown as Area) ? 2.5 : 1),
          updateTriggers: { getLineColor: [picked, pickedGroups], getLineWidth: [picked, pickedGroups] },
        }),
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
        new PathLayer<Branch>({
          id: "proposed-lines",
          data: branches.filter((b) => kindOf(b.element.items)),
          ...along,
          getColor: (b) => [...KIND_COLORS[kindOf(b.element.items)!], 110],
          getWidth: lineWidth * 2 + 8,
          updateTriggers: { getColor: [kinds] },
        }),
        new ScatterplotLayer<Bus>({
          id: "proposed-buses",
          data: buses.filter((b) => kindOf(b.items)),
          radiusUnits: "pixels",
          getPosition: (b) => b.position,
          getRadius: (b) => outlineOf(b).radius + 6,
          getFillColor: (b) => [...KIND_COLORS[kindOf(b.items)!], 130],
          updateTriggers: { getFillColor: [kinds], getRadius: [selection, draft, radius] },
        }),
        // Not visible. Makes small dots easier to click, below all that can be seen, such as a
        // short line.
        new ScatterplotLayer<Bus>({
          id: "around-buses",
          data: buses.filter(({ rank }) => rank === 0),
          pickable: true,
          radiusUnits: "pixels",
          getPosition: (b) => b.position,
          getRadius: clickRadius(radius, drawn.distance, zoom),
          getFillColor: [0, 0, 0, 0],
        }),
        new PathLayer<Branch>({
          id: "lines",
          data: lines,
          pickable: true,
          ...along,
          getColor: (b) =>
            faded(
              changed
                ? (changed(b.element)?.color ?? UNCOMPARED)
                : branchColor(b.element.type, flowOf(b.element, flows)?.loading),
              isFaded(b.element.items),
            ),
          getWidth: (b) => lineWidth * (anySelected(b.element) ? 1.75 : 1),
          // In a list, because deck.gl sees no difference between two maps.
          updateTriggers: { getColor: [flows, changed, ...stands], getWidth: [selection, draft, lineWidth] },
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
            faded(
              draft && anySelected(b)
                ? ACCENT
                : changed
                  ? (changed({ type: b.type, name: b.name })?.color ?? UNCOMPARED)
                  : TYPE_COLORS[b.type],
              isDotFaded(b),
            ),
          // A composite has the accent colour already.
          getLineColor: (b) =>
            !isMarked(b) ? faded(WHITE, isDotFaded(b)) : b.type === "Composite" ? TYPE_COLORS.Bus : ACCENT,
          getLineWidth: (b) => outlineOf(b).width,
          updateTriggers: {
            getFillColor: [changed, ...stands],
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
  }, [drawn, lines, isFaded, kinds, flows, changed, moment, selection, visible, radius, zoom, draft, pointer, areas, picked, pickedGroups]);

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
        padding: padding.current(),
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

  useEffect(() => {
    if (!moved.current) fit.current();
  }, [room]);

  useRequest(
    "look_at",
    ({ components, zoom }) => {
      const buses = busesOf(items, components ?? []).flatMap(
        (name) => drawn.byName.get(drawing.spotOf(name) ?? "") ?? [],
      );
      moved.current = Boolean(components?.length || zoom);
      if (!moved.current) return fit.current();
      lookAt(map.current!, buses.map(({ position }) => position), zoom, padding.current());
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

  const measured = scale ? [scale.low, scale.high] : [];
  const { factor, unit } = readable(measured, shapes?.found.unit ?? "");
  const amount = (value: number) => formatShort(value / factor);
  const label = `${shapes?.found.label}${isPriceNow ? ` at ${shortTime(moment.snapshot)}` : ""}`;
  /** What an area stands for, and its value. */
  const describeArea = ({ shape, refersTo, value }: Area) => {
    const isRegion = !refersTo || !(refersTo in CATALOGUE);
    const buses = isRegion ? [`${shape.count} ${shape.count === 1 ? "bus" : "buses"}`] : [];
    const facts = value === null ? [] : [`${label}: ${amount(value)} ${unit}`.trim()];
    return [`${refersTo} ${shape.label}`, ...buses, ...facts].join(", ");
  };
  const most = scale && (scale.isBalance ? Math.max(-scale.low, scale.high) : scale.high);

  return (
    <section className="view" aria-label="Map" data-drawing={draft !== null}>
      <div ref={container} className="map" onPointerLeave={() => { setHovered(null); card.leave(); }} />
      {card.shown && (
        <SiteCard
          {...card.shown}
          sites={drawn.sites.get(card.shown.place) ?? []}
          kinds={kinds}
          factsOf={(element) => describe([element], flows, prices, exchanges, drawn.byName, changed)[0]!.facts}
          onEnter={card.enter}
          onLeave={card.exit}
        />
      )}
      {hovered && !card.shown && (
        <Tip x={hovered.x} y={hovered.y}>
          {hovered.area && <div>{describeArea(hovered.area)}</div>}
          {describe(hovered.elements, flows, prices, exchanges, drawn.byName, changed).map(({ name, facts }) => (
            <div key={name}>{[name, ...facts].join(", ")}</div>
          ))}
        </Tip>
      )}
      {scale && most !== null && (
        <p className="area-scale" data-floats>
          {label}: {amount(scale.isBalance ? -most : scale.low)}{" "}
          <Ramp gradient={scale.isBalance ? BALANCE_GRADIENT : AREA_GRADIENT} /> {amount(most)} {unit}
        </p>
      )}
      {drawn.unplaced > 0 && (
        <p className="unplaced">
          {drawn.buses.length === 0
            ? "The buses have no coordinates in degrees. Set x and y to see them here, or switch to the schematic."
            : `Not shown, because x and y are not in degrees: ${drawn.unplaced} of the buses and composites.`}
        </p>
      )}
    </section>
  );
}
