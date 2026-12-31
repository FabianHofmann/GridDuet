import type { PickingInfo } from "@deck.gl/core";
import { GeoJsonLayer, IconLayer, LineLayer, PathLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import { MapboxOverlay } from "@deck.gl/mapbox";
import type { Map as MapLibre } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { useDrawnChanges } from "../../core/changes";
import { DARK_TEXT, LIGHT_TEXT, branchColor, faded, isLight, palette, shade, stronger, type Rgb } from "../../core/colors";
import { carrierOf, countCarriers } from "../../core/carriers";
import { CATALOGUE, isBranch, type Element } from "../../core/catalogue";
import type { Exchange, Item } from "../../core/generated";
import { busesOf, covers } from "../../core/look";
import { useRequest } from "../../core/opened";
import { keep, recall } from "../../core/kept";
import { openMenu } from "../../core/menu";
import { useFlows, type Flow } from "../../core/moment";
import { useMotion } from "../../core/motion";
import type { PanelProps } from "../../core/panels";
import { draftBuses, editDraft, pickDrawn } from "../../core/draft";
import { openComposite, useDrawn } from "../../core/drawn";
import { useCarrierColors, useTechnologyColors, useFocus, useFocusedNetwork } from "../../core/focus";
import { FEW } from "../../core/standout";
import { SIGNS, refKey as key } from "../../core/preview";
import { kindOf as sharedKind } from "../../core/sketch";
import type { Point } from "../../core/places";
import { useShapes } from "../../core/shapes";
import { useShortTime } from "../../ui/useShortTime";
import { chooseListed, useStore } from "../../core/store";
import { useTheme } from "../../core/theme";
import { createMap, lookAt, paddingOf, type Reserved } from "../../ui/basemap";
import { inWords } from "../../ui/exchange";
import { Ramp } from "../../ui/Ramp";
import { useRoom } from "../../ui/room";
import { formatShort, scaleOf } from "../../ui/scale";
import { Tip } from "../../ui/Tip";
import {
  badgeOffset,
  clickRadius,
  covered,
  declutter,
  dotRadius,
  outline,
  worldSize,
} from "./declutter";
import { areaAt, paint, priceOf, type Area } from "./areas";
import { arrange, badgeWidth, type Badge, type Bus, type Site } from "./arrange";
import { amountOf, rateOf } from "../../core/units";
import { fading, layered } from "./fading";
import { FlowArrows, secondOfLoop, widthOf } from "./FlowArrows";
import { along as alongOf, arrowSize, beside, bundle, flowWidth, loadsOf, measure, paceOf, speedOf, type Lane, type Pace } from "./lanes";
import { HEIGHT, PLATES, useAtlas, type Plate } from "./pictures";
import { pictureOf, technologyOf } from "./technology";
import { routesOf } from "./routes";
import { SiteCard, useSiteCard } from "./SiteCard";
import "./map.css";

const FONT = "Figtree Variable, system-ui, sans-serif";
/** What is visible is decided anew when the zoom has changed this much. */
const ZOOM_STEP = 0.25;
/** In pixels. A shorter line has no room for an arrow. */
const SHORTEST_ARROW = 14;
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
function hasMore(sites: Map<string, Site[]>, place: string) {
  const [first, ...others] = sites.get(place) ?? [];
  return others.length > 0 || (first?.attached.length ?? 0) > 0;
}

export default function MapView({ withResults = false }: PanelProps) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre>(null);
  const overlay = useRef<MapboxOverlay>(null);
  const reserve = useRef<(boxes: Reserved[]) => void>(() => {});
  const fitted = useRef<number>(null);
  /** What is under the pointer, and where that is in the window. */
  const [hovered, setHovered] = useState<{ elements: Element[]; area?: Area; x: number; y: number } | null>(null);
  /** Everything at the bus under the pointer, to click it more easily. */
  const card = useSiteCard();
  const fit = useRef(() => {});
  const moved = useRef(false);
  /** Whether someone has clicked the empty map to say where the first bus goes. */
  const placed = useRef(false);
  const room = useRoom(container);
  const padding = useRef(() => paddingOf(room, 0));
  padding.current = () => paddingOf(room, container.current?.clientHeight ?? 0);
  const viewport = withResults ? "map with results" : "map";
  const [zoom, setZoom] = useState(4.5);
  const { drawing, kinds } = useDrawn(!withResults);
  const { items } = drawing;
  const itemsOf = useStore((s) => s.itemsOf);
  const { flows, prices, exchanges, moment } = useFlows(withResults);
  const { isMoving } = useMotion();
  const { isDark } = useTheme();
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
  const focus = useFocus(!withResults);
  const network = useFocusedNetwork(focus, !withResults) ?? drawing;
  const colorOf = useCarrierColors();
  const technologyColor = useTechnologyColors();
  const atlas = useAtlas();
  /** What stands out. Without a focus on some energy carriers, that is everything. */
  const front = useMemo(() => (network === drawing ? drawn : arrange(network, routes)), [network, drawing, drawn, routes]);
  const drawnNow = useRef(front);
  drawnNow.current = front;
  /** Everything at each place, with what stands out first. */
  const sites = useMemo(() => {
    if (front === drawn) return drawn.sites;
    const nameOf = ({ element }: Site) => key(element);
    const all = new Map(front.sites);
    for (const [place, theirs] of drawn.sites) {
      const own = front.sites.get(place) ?? [];
      const known = new Set(own.map(nameOf));
      all.set(place, [...own, ...theirs.filter((site) => !known.has(nameOf(site)))]);
    }
    return all;
  }, [front, drawn]);
  const sitesNow = useRef(sites);
  sitesNow.current = sites;
  const results = useStore((s) => (withResults ? s.results : null));
  const capacities = useMemo(
    () =>
      new Map(
        (results?.tables ?? []).flatMap(({ type, rows }) =>
          rows.flatMap(({ name, capacity }): [string, number][] =>
            typeof capacity === "number" ? [[key({ type, name: String(name) }), capacity]] : [],
          ),
        ),
      ),
    [results],
  );
  const lanes = useMemo(
    () => bundle(front, network, (items) => sharedKind(items, kinds) ?? ""),
    [front, network, kinds],
  );
  const loads = useMemo(() => loadsOf(lanes, flows, capacities), [lanes, flows, capacities]);
  /** The arrows go on from where they are when the loading changes. */
  const lastPaces = useRef(new WeakMap<Lane, Pace>());
  const paces = useMemo(() => {
    const second = secondOfLoop();
    for (const [lane, { loading }] of loads)
      lastPaces.current.set(lane, paceOf(lastPaces.current.get(lane), speedOf(loading), second));
    return new Map([...loads.keys()].map((lane) => [lane, lastPaces.current.get(lane)!]));
  }, [loads]);
  /** What lies behind, only to see where it is. */
  const behind = useMemo(
    () => (front === drawn ? [] : layered(bundle(drawn, drawing), () => true, ({ way }) => way)),
    [front, drawn, drawing],
  );
  /** What is marked. The energy carriers that are selected stand out as a whole, without marks. */
  const isOfCarriers = focus.carriers !== null && pickedGroups.every(({ group }) => group === "bus_carrier");
  const marked = isOfCarriers ? picked : selection;
  /** What does not fade. If only energy carriers are selected, the others are behind already. */
  const kept = isOfCarriers && picked.length === 0 ? picked : selection;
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
  }, [shapes?.found, shownLayers, isPriceNow && pricesNow, isDark]);
  // Other colours leave the borders as they are. It takes long to divide those into triangles.
  const borders = useMemo(() => areas, [shapes?.found, shownLayers]);
  const areasNow = useRef(areas);
  areasNow.current = areas;

  useEffect(() => {
    // data-agent: look_at select
    const { map: view, remove, reserve: keepClear } = createMap(container.current!, (from, to, event) => {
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
      onClick: (info: PickingInfo<Bus | Badge | Lane>, event) => {
        const { ctrlKey, metaKey } = mouseOf(event);
        const { object, coordinate } = info;
        // Also on top of something else, because buses can be close together or share a place.
        if (coordinate && useStore.getState().draft?.type === "Bus") {
          const [x, y] = coordinate.map((value) => value.toFixed(4)) as [string, string];
          // Whoever clicks has chosen the part to see, so the map does not fit itself to the new bus.
          const { itemsOf } = useStore.getState();
          if (fitted.current !== itemsOf) placed.current = true;
          fitted.current = itemsOf;
          moved.current = true;
          return editDraft({ x, y });
        }
        const area = coordinate && !object && !useStore.getState().draft && areaAt(areasNow.current, coordinate as Point);
        if (area) return pickArea(area, mouseOf(event));
        const host = object && "bus" in object ? object.bus.elements[0] : undefined;
        const bus = host?.type === "Bus" ? host.items[0] : undefined;
        pickDrawn(object?.elements ?? [], ctrlKey || metaKey, bus);
      },
      onHover: ({ object, x, y, coordinate }: PickingInfo<Bus | Badge | Lane>, event) => {
        const { left, top } = container.current!.getBoundingClientRect();
        // While something new is drawn, a click on an area does nothing.
        const area = object || !coordinate || useStore.getState().draft ? undefined : areaAt(areasNow.current, coordinate as Point);
        view.getCanvas().style.cursor = object || area ? "pointer" : "";
        setHovered(object || area ? { elements: object?.elements ?? [], area, x: left + x, y: top + y } : null);
        const bus = object && ("bus" in object ? object.bus : "position" in object ? object : undefined);
        const place = bus?.position.join();
        const isPressed = mouseOf(event).buttons > 0;
        if (!bus || !place || isPressed || useStore.getState().draft || !hasMore(sitesNow.current, place))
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
      const [only, ...others] = (object as Bus | Badge | Lane | undefined)?.elements ?? [];
      if (only?.type !== "Composite" || others.length > 0) return;
      // Instead of zooming in.
      event.preventDefault();
      openComposite(only.name, true);
    });
    // data-agent: select step
    view.on("contextmenu", ({ point, originalEvent }) => {
      const { object } = layers.pickObject({ ...point, radius: TOLERANCE }) ?? {};
      const elements = (object as Bus | Badge | Lane | undefined)?.elements ?? [];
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
      // The view of an empty map would hide the first buses, if they are elsewhere.
      if (!moved.current || drawnNow.current.buses.length === 0) return;
      const { lng, lat } = view.getCenter();
      keep(viewport, fitted.current, { center: [lng, lat], zoom: view.getZoom() });
    });
    view.on("resize", () => {
      if (!moved.current) fit.current();
    });
    map.current = view;
    overlay.current = layers;
    reserve.current = keepClear;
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
    const chosen = new Set(marked.map(key));
    const anyChosen = (items: Item[]) =>
      items.some((item) => chosen.has(key(item)) || kinds.has(key(item)));
    const withAsset = new Set(front.badges.filter((b) => anyChosen(b.items)).map((b) => b.bus));
    const isChosen = (bus: Bus) => anyChosen(bus.items) || withAsset.has(bus);
    const first = front.buses.filter(isChosen);
    const order = first.length
      ? [...first, ...front.buses.filter((bus) => !isChosen(bus))]
      : front.buses;
    return declutter(order, zoom, radius);
  }, [front, zoom, radius, marked, kinds]);
  useEffect(() => {
    reserve.current(
      front.buses.flatMap((bus) =>
        covered(bus, visible, radius).map((box) => ({ ...box, position: bus.position })),
      ),
    );
  }, [front, visible, radius]);

  const lineWidth = Math.max(1.25, radius / 2);
  // Many energy carriers side by side need thinner lines.
  const isDense = focus.isColored && (focus.carriers?.length ?? FEW) >= FEW;
  const widest = isDense ? lineWidth * 2 : Math.max(7, lineWidth * 2.25);
  const sizes = useMemo(() => measure(lanes, capacities, lineWidth, widest), [lanes, capacities, lineWidth, widest]);
  const paths = useMemo(
    () => new Map(lanes.map((lane) => [lane, beside(lane.path, sizes.get(lane)!.shift / worldSize(zoom))])),
    [lanes, sizes, zoom],
  );

  /** How far along each point of these paths is. */
  const ways = useMemo(() => new Map([...paths].map(([lane, path]) => [lane, alongOf(path)])), [paths]);

  /** What fades, and the lines in the order to draw. Not again for each moment, because the
      routes of thousands of lines take a while. */
  const { isFaded, isNameFaded, isDotFaded: isUnderBadge, isAside, lines } = useMemo(() => {
    const chosen = new Set(kept.map(key));
    /** With results, a bus stands for everything at it, as in the numbers below. */
    const stays = withResults ? covers(items, kept) : (item: Item) => chosen.has(key(item));
    const found = fading(
      { buses: front.buses, badges: front.badges, branches: lanes },
      // While something new is drawn, all buses can be clicked.
      (item) => !draft && stays(item),
      (item) => kinds.has(key(item)),
    );
    const { isFading, isFaded } = found;
    /** What leads from one energy carrier to another says little in a network of many. */
    const aside = new Set(
      focus.isColored
        ? lanes.filter(({ carrier, items }) => carrier === null && !(isFading && !isFaded(items)) && !sharedKind(items, kinds))
        : [],
    );
    // The widest first, so that it covers nothing.
    const sorted = lanes.toSorted(
      (a, b) => Number(aside.has(b)) - Number(aside.has(a)) || sizes.get(b)!.width - sizes.get(a)!.width,
    );
    const lines = isFading
      ? layered(sorted, ({ items }) => isFaded(items), ({ way, carrier }) => `${way} ${carrier}`)
      : sorted;
    return { ...found, isAside: (lane: Lane) => aside.has(lane), lines };
  }, [front, lanes, sizes, items, withResults, kept, kinds, focus, draft === null]);

  /** The same ones at each moment, so that only their numbers change while the results play. */
  const directed = useMemo(
    () => lines.filter((lane) => !isAside(lane) && (ways.get(lane)?.[0]?.[1] ?? 0) * worldSize(zoom) >= SHORTEST_ARROW),
    [lines, isAside, ways, zoom],
  );

  useEffect(() => {
    const { accent, ink, paper, uncompared, kinds: kindColors, types: typeColors } = palette();
    const { buses, badges } = front;
    const { byName } = drawn;
    const drafted = draftBuses(draft);
    // While something new is drawn, only its own buses stand out.
    const chosen = new Set(
      drafted.length ? drafted.map((name) => `Bus/${name}`) : marked.map(key),
    );
    const selected = (item: Item) => chosen.has(key(item));
    const anySelected = ({ items }: { items: Item[] }) => items.some(selected);
    /** What the agent proposes for these. */
    const kindOf = (items: Item[]) => sharedKind(items, kinds);
    const isDotFaded = (bus: Bus) => isUnderBadge(bus, visible.badges.has(bus.name));
    /** What the colours depend on. */
    const stands = [marked, kept, draft, kinds, front, visible, focus, colorOf, isDark];
    const sizeOf = (lane: Lane) => sizes.get(lane)!;
    const loadOf = (lane: Lane) => loads.get(lane)!;
    const along = {
      widthUnits: "pixels" as const,
      jointRounded: true,
      getPath: (lane: Lane) => paths.get(lane)!,
    };
    /** A simple network can be seen well in the background, too. */
    const isMany = countCarriers(items).size > FEW;
    const own = ({ carrier }: Lane) => (focus.isColored && carrier !== null ? colorOf(carrier) : null);
    const colorOfLane = (lane: Lane): Rgb => {
      const [first] = lane.elements as [Element];
      if (changed) {
        const all = lane.elements.flatMap((element) => changed(element) ?? []);
        return all.length ? all.reduce((a, b) => (b.size > a.size ? b : a)).color : uncompared;
      }
      const color = own(lane);
      const { loading } = loadOf(lane);
      if (color) return loading === null ? color : shade(color, loading);
      return branchColor(first.type, loading);
    };
    const isFlow = moment !== null && !changed;
    const flowWidthOf = (lane: Lane) => flowWidth(sizeOf(lane), loadOf(lane).power ?? 0);
    const markedLanes = draft ? [] : lines.filter(({ items }) => items.some(selected));
    /** A new branch fills its buses instead. */
    const isMarked = (bus: Bus) => !draft && anySelected(bus);
    const markedAt = new Map<string, number[]>();
    for (const bus of buses.filter(isMarked)) {
      const place = bus.position.join();
      markedAt.set(place, [...(markedAt.get(place) ?? []), bus.rank]);
    }
    /** Several buses at one place have the usual colour, as they can carry different things. */
    const colorOfBus = ({ type, elements: [first, ...others] }: Bus) =>
      (focus.carriers && first?.type === "Bus" && !others.length && colorOf(carrierOf(first.items[0]!))) ||
      typeColors[type];
    const outlineOf = (bus: Bus) => {
      const inside = markedAt.get(bus.position.join())?.filter((rank) => rank < bus.rank).length;
      return outline(radius, bus.rank, isMarked(bus), inside ?? 0);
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

    const colorOfBadge = ({ type, elements }: Badge): Rgb => {
      const technology = type === "Load" ? null : technologyOf(elements);
      return (technology && technologyColor(technology)) || typeColors[type];
    };
    const inkOf = (badge: Badge) => (isLight(colorOfBadge(badge)) ? DARK_TEXT : LIGHT_TEXT);
    /** Says how much is at a bus whose badges do not fit. It works like them. */
    const marks = buses.flatMap((bus) => {
      const offset = visible.hidden.get(bus.name);
      if (!offset) return [];
      const elements = badges.filter((badge) => badge.bus === bus).flatMap((badge) => badge.elements);
      const [first] = elements;
      if (!first) return [];
      const items = elements.flatMap((element) => element.items);
      return [{ bus, type: first.type, elements, items, offset, shift: 0, text: `+${elements.length}` }];
    });
    /** Pictures of what is at the buses. */
    const badgeLayers = () => {
      const { image, cells } = atlas!;
      const shown = badges.filter((b) => visible.badges.has(b.bus.name));
      const plateOf = ({ text }: Badge): Plate => (!text ? "round" : text.length > 2 ? "longer" : "long");
      const offset = (badge: Badge, beside = 0): [number, number] => {
        const [right, down] = badgeOffset(radius, badge.bus.rank);
        return [right + badge.shift + badgeWidth(badge.text) / 2 + beside, down];
      };
      const images = {
        data: shown,
        iconAtlas: image as never,
        iconMapping: cells,
        sizeUnits: "pixels" as const,
        getPosition: (b: Badge) => b.bus.position,
      };
      const triggers = { getColor: stands, getPixelOffset: radius };
      /** A plate behind the picture: larger ones are its outline. */
      const plate = (id: string, data: Badge[], size: number, colorOf: (b: Badge) => Rgb) =>
        new IconLayer<Badge>({
          ...images,
          id,
          data,
          pickable: size === HEIGHT,
          getIcon: plateOf,
          getSize: size,
          getPixelOffset: (b) => offset(b),
          getColor: (b) => faded(colorOf(b), isFaded(b.items)),
          updateTriggers: triggers,
        });
      const isOutlined = ({ items }: Badge) => kindOf(items) !== undefined || (!draft && items.some(selected));
      return [
        plate("asset-marks", shown.filter(isOutlined), HEIGHT + 8, ({ items }) => {
          const kind = kindOf(items);
          return kind ? kindColors[kind] : accent;
        }),
        plate("asset-edges", shown, HEIGHT + 3, () => paper),
        plate("assets", shown, HEIGHT, colorOfBadge),
        new IconLayer<Badge>({
          ...images,
          id: "asset-pictures",
          getIcon: pictureOf,
          getSize: 16,
          getPixelOffset: (b) => offset(b, b.text ? HEIGHT / 2 - PLATES[plateOf(b)] / 2 + 1 : 0),
          getColor: (b) => faded(inkOf(b), isFaded(b.items)),
          updateTriggers: triggers,
        }),
        new TextLayer<Badge>({
          id: "asset-counts",
          data: shown.filter(({ text }) => text),
          getPosition: (b) => b.bus.position,
          getPixelOffset: (b) => offset(b, HEIGHT / 2 - 3),
          getText: (b) => b.text,
          getSize: 13,
          getColor: (b) => faded(inkOf(b), isFaded(b.items)),
          fontFamily: FONT,
          fontWeight: 700,
          updateTriggers: triggers,
        }),
      ];
    };

    const fills = new Map(areas.map(({ shape, fill }) => [shape, fill]));
    const pickedAreas = borders.filter(isPicked);
    overlay.current?.setProps({
      layers: [
        new GeoJsonLayer({
          id: "areas",
          data: borders as never,
          stroked: false,
          getFillColor: (area) => fills.get((area as unknown as Area).shape) ?? [0, 0, 0, 0],
          updateTriggers: { getFillColor: [areas] },
        }),
        // All of them above the colours, so that a zone does not hide the border of its country.
        new GeoJsonLayer({
          id: "borders",
          data: borders as never,
          filled: false,
          lineWidthUnits: "pixels",
          pointRadiusUnits: "pixels",
          getPointRadius: 4,
          getLineColor: (area) => [...(area as unknown as Area).border, 200],
          getLineWidth: 1,
        }),
        new GeoJsonLayer({
          id: "picked-borders",
          data: pickedAreas as never,
          filled: false,
          lineWidthUnits: "pixels",
          pointRadiusUnits: "pixels",
          getPointRadius: 4,
          getLineColor: accent,
          getLineWidth: 2.5,
        }),
        new PathLayer<Lane>({
          id: "behind-lines",
          data: behind,
          // Among many, a click beside a line should not find one of them.
          pickable: !isMany,
          widthUnits: "pixels",
          getPath: ({ path }) => path,
          getColor: ({ carrier }) => [...ink, isMany ? (carrier === null ? 10 : 34) : 80],
          getWidth: isMany ? 1 : 2,
          updateTriggers: { getColor: [isDark] },
        }),
        new ScatterplotLayer<Bus>({
          id: "behind-buses",
          data: front === drawn ? [] : drawn.buses.filter(({ rank }) => rank === 0),
          pickable: true,
          radiusUnits: "pixels",
          getPosition: (b) => b.position,
          getRadius: isMany ? 2 : radius / 2,
          getFillColor: [...ink, isMany ? 60 : 90],
        }),
        // Below all else, so that it hides nothing. A proposal has its own halo.
        new ScatterplotLayer<Bus>({
          id: "selected-buses",
          data: buses.filter((b) => isMarked(b) && !kindOf(b.items)),
          radiusUnits: "pixels",
          getPosition: (b) => b.position,
          getRadius: (b) => outlineOf(b).halo,
          getFillColor: [...accent, 70],
          updateTriggers: { getRadius: [marked, radius] },
        }),
        new PathLayer<Lane>({
          id: "proposed-lines",
          data: lanes.filter((b) => kindOf(b.items)),
          ...along,
          getColor: (b) => [...kindColors[kindOf(b.items)!], 110],
          getWidth: (b) => sizeOf(b).width + 12,
          updateTriggers: { getColor: [kinds, isDark], getWidth: [sizes], getPath: [paths] },
        }),
        new ScatterplotLayer<Bus>({
          id: "proposed-buses",
          data: buses.filter((b) => kindOf(b.items)),
          radiusUnits: "pixels",
          getPosition: (b) => b.position,
          getRadius: (b) => outlineOf(b).radius + 6,
          getFillColor: (b) => [...kindColors[kindOf(b.items)!], 130],
          updateTriggers: { getFillColor: [kinds, isDark], getRadius: [marked, draft, radius] },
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
        // A selected branch has an outline, as a selected bus does.
        ...(["outline", "gap"] as const).map(
          (part) =>
            new PathLayer<Lane>({
              id: `selected-${part}`,
              data: markedLanes,
              ...along,
              getColor: part === "outline" ? accent : paper,
              getWidth: (lane) => sizeOf(lane).width + (part === "outline" ? 8 : 3),
              updateTriggers: { getWidth: [sizes], getPath: [paths] },
            }),
        ),
        // How wide a branch is says its capacity. At a moment, the part that is in use is filled.
        ...(["capacity", "flow"] as const).map((part) => {
          const isTrack = part === "capacity" && isFlow;
          return new PathLayer<Lane>({
            id: part === "capacity" ? "lines" : "flow-lines",
            data: part === "capacity" ? lines : isFlow ? lines.filter((lane) => loadOf(lane).power !== 0) : [],
            pickable: true,
            ...along,
            getColor: (lane) => {
              if (isAside(lane)) return [...ink, part === "flow" ? 0 : 16];
              const { isEmpty } = sizeOf(lane);
              const color = isTrack && loadOf(lane).power !== null ? shade(own(lane) ?? typeColors.Line, 0) : colorOfLane(lane);
              return faded(color, isFaded(lane.items), isEmpty ? 90 : 255);
            },
            getWidth: (lane) => {
              const { width } = sizeOf(lane);
              const { power } = loadOf(lane);
              if (isAside(lane)) return 1;
              return part === "flow" && power !== null ? flowWidth(sizeOf(lane), power) : width;
            },
            // In a list, because deck.gl sees no difference between two maps.
            updateTriggers: { getColor: [loads, changed, ...stands], getWidth: [loads, sizes, ...stands], getPath: [paths] },
          });
        }),
        new LineLayer<{ from: Point; to: Point }>({
          id: "new-line",
          data: newLine,
          widthUnits: "pixels",
          getSourcePosition: (d) => d.from,
          getTargetPosition: (d) => d.to,
          getColor: [...accent, 170],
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
          getFillColor: [...accent, 90],
          getLineColor: accent,
          getLineWidth: 2,
        }),
        new FlowArrows<Lane>({
          id: "flows",
          data: isFlow ? directed : [],
          ...along,
          isMoving,
          getAlong: (lane) => ways.get(lane)!,
          getFlow: (lane) => {
            const { power } = loadOf(lane);
            const { speed, start } = paces.get(lane)!;
            return power ? [Math.sign(power) * speed, arrowSize(flowWidthOf(lane)), start] : [0, 0, 0];
          },
          getWidth: (lane) => widthOf(arrowSize(flowWidthOf(lane))),
          getColor: (lane) => faded(stronger(colorOfLane(lane)), isFaded(lane.items)),
          updateTriggers: {
            getPath: [paths],
            getAlong: [ways],
            getFlow: [loads, sizes],
            getWidth: [loads, sizes],
            getColor: [loads, ...stands],
          },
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
                ? accent
                : changed
                  ? (changed({ type: b.type, name: b.name })?.color ?? uncompared)
                  : colorOfBus(b),
              isDotFaded(b),
            ),
          // A composite has the accent colour already.
          getLineColor: (b) =>
            !isMarked(b) ? faded(paper, isDotFaded(b)) : b.type === "Composite" ? typeColors.Bus : accent,
          getLineWidth: (b) => outlineOf(b).width,
          updateTriggers: {
            getFillColor: [changed, ...stands],
            getLineColor: stands,
            getRadius: [marked, draft, radius],
            getLineWidth: [marked, draft, radius],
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
          getColor: (b) => faded(ink, isNameFaded(b)),
          getPixelOffset: (b) => [0, visible.labels.get(b.name) ?? 0],
          characterSet: "auto",
          fontFamily: FONT,
          background: true,
          getBackgroundColor: (b) => faded(paper, isNameFaded(b), 215),
          backgroundPadding: [3, 1],
          updateTriggers: {
            getPixelOffset: visible,
            getText: [kinds],
            getColor: stands,
            getBackgroundColor: stands,
          },
        }),
        ...(atlas ? badgeLayers() : []),
        new TextLayer<Badge & { offset: [number, number] }>({
          id: "hidden-assets",
          data: marks,
          pickable: true,
          getPosition: (b) => b.bus.position,
          getPixelOffset: (b) => b.offset,
          getText: (b) => b.text,
          getSize: 11,
          getColor: (b) => faded(!draft && b.items.some(selected) ? accent : ink, isFaded(b.items)),
          fontFamily: FONT,
          fontWeight: 700,
          background: true,
          getBackgroundColor: (b) => faded(paper, isFaded(b.items)),
          getBorderColor: (b) => faded(ink, isFaded(b.items), 150),
          getBorderWidth: 1,
          backgroundPadding: [3, 1],
          updateTriggers: { getPixelOffset: visible, getColor: stands, getBackgroundColor: stands, getBorderColor: stands },
        }),
      ],
    });
  }, [drawn, front, lines, isFaded, sizes, loads, paths, behind, focus, colorOf, atlas, items, kinds, changed, moment, marked, visible, radius, zoom, draft, pointer, areas, borders, picked, pickedGroups, directed, ways, paces, isMoving, isDark]);

  useEffect(() => {
    const points = drawn.buses.map((bus) => bus.position);
    if (points.length === 0 && !placed.current) fitted.current = null;
    if (points.length === 0) return;
    // The first bus is where the click was, so the map stays. Others may be far away.
    const isElsewhere = placed.current && !points.some((point) => map.current?.getBounds().contains(point));
    if (isElsewhere) fitted.current = null;
    placed.current = false;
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
    const before = isElsewhere ? undefined : recall<{ center: Point; zoom: number }>(viewport, itemsOf);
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
  const currency = useStore((s) => s.session!.currency);
  const { factor, unit } = scaleOf(measured, { unit: shapes?.found.unit ?? "", currency });
  const amount = (value: number) => formatShort(value / factor);
  const shortTime = useShortTime();
  const label = `${shapes?.found.label}${isPriceNow ? ` at ${shortTime(moment.snapshot)}` : ""}`;
  /** What an area stands for, and its value. */
  const describeArea = ({ shape, refersTo, value }: Area) => {
    const isRegion = !refersTo || !(refersTo in CATALOGUE);
    const buses = isRegion ? [`${shape.count} ${shape.count === 1 ? "bus" : "buses"}`] : [];
    const facts = value === null ? [] : [`${label}: ${amount(value)} ${unit}`.trim()];
    return [`${refersTo} ${shape.label}`, ...buses, ...facts].join(", ");
  };
  const unmarked = [...visible.hidden.values()].filter((mark) => mark === null).length;
  const most = scale && (scale.isBalance ? Math.max(-scale.low, scale.high) : scale.high);

  return (
    <section className="view" aria-label="Map" data-drawing={draft !== null}>
      <div ref={container} className="map" onPointerLeave={() => { setHovered(null); card.leave(); }} />
      {card.shown && (
        <SiteCard
          {...card.shown}
          sites={sites.get(card.shown.place) ?? []}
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
          <Ramp gradient={palette().gradients[scale.isBalance ? "balance" : "area"]} /> {amount(most)} {unit}
        </p>
      )}
      {unmarked > 0 && (
        <p className="symbols-hidden" data-floats>
          Symbols do not fit at {unmarked} {unmarked === 1 ? "place" : "places"}. Zoom in to see them.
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
