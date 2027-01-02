import {
  Map as MapLibre,
  NavigationControl,
  setWorkerUrl,
  type GeoJSONSource,
  type LayerSpecification,
  type Point,
  type StyleSpecification,
} from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import "./basemap.css";
import { useTheme } from "../core/theme";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";

setWorkerUrl(workerUrl);

const BASEMAP = "https://tiles.openfreemap.org/styles";
const LIGHT = { style: "positron", plain: "#f3f3f3" };
const DARK = { style: "dark", plain: "#1d1f20" };
/** What the dark map draws. Its own colours are almost black. */
const DARK_MAP = { water: "#151617", green: "#222525", line: "#2b2e2f", border: "#4a5051", name: "#868d8e" };
const blank = (color: string) => ({
  version: 8 as const,
  sources: {},
  layers: [
    { id: "background", type: "background" as const, paint: { "background-color": color } },
  ],
});

/** A box in pixels that belongs to a point of the map. */
export interface Reserved {
  position: [number, number];
  /** From the point to the middle of the box, to the right and down. */
  offset: [number, number];
  size: [number, number];
}

const RESERVED = "reserved";
/** Sizes are rounded up to this, so that few images are enough. */
const STEP = 8;

const featuresOf = (boxes: Reserved[]) => ({
  type: "FeatureCollection" as const,
  features: boxes.map(({ position, offset, size }) => ({
    type: "Feature" as const,
    geometry: { type: "Point" as const, coordinates: position },
    properties: {
      offset,
      image: [RESERVED, ...size.map((length) => Math.ceil(length / STEP) * STEP)].join("-"),
    },
  })),
});

function darkColor({ id, type }: LayerSpecification): string {
  if (id.startsWith("water")) return DARK_MAP.water;
  if (id.startsWith("boundary")) return DARK_MAP.border;
  if (type === "line" || id === "building") return DARK_MAP.line;
  return /wood|park/.test(id) ? DARK_MAP.green : DARK.plain;
}

/** The same map in the greys of the dark page. */
function inGrey(style: StyleSpecification): StyleSpecification {
  const layers = style.layers.map((layer) => {
    const paint: Record<string, unknown> = { ...layer.paint };
    if (layer.type === "symbol") Object.assign(paint, { "text-color": DARK_MAP.name, "text-halo-color": DARK.plain });
    else for (const key of Object.keys(paint)) if (key.endsWith("-color")) paint[key] = darkColor(layer);
    return { ...layer, paint } as LayerSpecification;
  });
  return { ...style, layers };
}

/** With invisible images on top. The map places those first, and hides its names below them. */
const withReserved = (style: StyleSpecification, boxes: Reserved[]): StyleSpecification => ({
  ...style,
  sources: { ...style.sources, [RESERVED]: { type: "geojson", data: featuresOf(boxes) } },
  layers: [
    ...style.layers,
    {
      id: RESERVED,
      type: "symbol",
      source: RESERVED,
      layout: {
        "icon-image": ["get", "image"],
        "icon-offset": ["get", "offset"],
        "icon-allow-overlap": true,
        "icon-padding": 0,
      },
    },
  ],
});

/** Its distance from the edge. */
const MARGIN = 10;
/** The least, for one row, so that nothing moves when the background has loaded. */
const ROW = 34;

/** The credit wraps in a narrow map. What floats over the map stays above all of its rows. */
function makeRoom(container: HTMLElement) {
  const area = container.closest<HTMLElement>(".drawing, .pie-map");
  const credit = container.querySelector<HTMLElement>(".maplibregl-ctrl-attrib");
  if (!area || !credit) return () => {};
  const sizes = new ResizeObserver(() =>
    area.style.setProperty("--credit", `${Math.max(ROW, credit.offsetHeight + MARGIN)}px`),
  );
  sizes.observe(credit);
  return () => {
    sizes.disconnect();
    area.style.removeProperty("--credit");
  };
}

type OnBox = (from: Point, to: Point, event: MouseEvent) => void;

/** A map that cannot be turned. Without internet its background stays plain. */
export function createMap(container: HTMLElement, onBox?: OnBox, isFixed = false) {
  // Paper is light, and a file takes the picture as it is.
  const isDarkNow = () => !isFixed && useTheme.getState().isDark;
  const map = new MapLibre({
    container,
    style: blank((isDarkNow() ? DARK : LIGHT).plain),
    center: [10, 51],
    zoom: 4.5,
    dragRotate: false,
    touchPitch: false,
    boxZoom: onBox ? { boxZoomEnd: (_, from, to, event) => onBox(from, to, event) } : false,
    attributionControl: { compact: !isFixed },
    interactive: !isFixed,
    canvasContextAttributes: { preserveDrawingBuffer: isFixed },
  });
  map.touchZoomRotate.disableRotation();
  map.keyboard.disableRotation();
  if (!isFixed) map.addControl(new NavigationControl({ showCompass: false }), "bottom-left");
  const stopRoom = makeRoom(container);
  let reserved: Reserved[] = [];
  // In time for the first names, unlike the event for a missing image.
  map.setMissingStyleImageResolver((id) => {
    const [name, width, height] = id.split("-");
    if (name !== RESERVED || map.hasImage(id)) return;
    const size = { width: Number(width), height: Number(height) };
    map.addImage(id, { ...size, data: new Uint8Array(size.width * size.height * 4) });
  });
  let stop = new AbortController();
  const load = (isDark: boolean) => {
    stop.abort();
    stop = new AbortController();
    const { signal } = stop;
    const address = `${BASEMAP}/${(isDark ? DARK : LIGHT).style}`;
    return fetch(address, { signal })
      .then((response) => {
        if (response.ok && !signal.aborted)
          map.setStyle(address, { transformStyle: (_, style) => withReserved(isDark ? inGrey(style) : style, reserved) });
      })
      .catch(() => undefined);
  };
  /** When all of it is there, or as much as can be loaded. */
  const drawn = load(isDarkNow()).then(
    () =>
      new Promise<void>((resolve) => {
        map.once("idle", () => resolve());
        map.triggerRepaint();
      }),
  );
  const stopTheme = useTheme.subscribe(({ isDark }, before) => {
    if (isFixed || isDark === before.isDark) return;
    // Until the other background has loaded, or without internet.
    map.setStyle(blank((isDark ? DARK : LIGHT).plain));
    void load(isDark);
  });
  const remove = () => {
    stop.abort();
    stopTheme();
    stopRoom();
    map.remove();
  };
  /** Keep the names of the background away from here. */
  const reserve = (boxes: Reserved[]) => {
    reserved = boxes;
    map.getSource<GeoJSONSource>(RESERVED)?.setData(featuresOf(boxes));
  };
  return { map, remove, reserve, drawn };
}

export type Padding = Record<"top" | "right" | "bottom" | "left", number>;
const PADDING: Padding = { top: 60, bottom: 60, left: 90, right: 90 };
/** A network of this height can be read. */
const ENOUGH = 120;
/** The name of a bus is above it. */
const NAME = 24;

/** The space around what is shown, clear of what floats over the map, see `useRoom`. */
export function paddingOf(room: { top: string; bottom: string }, height: number): Padding {
  const needed = Math.max(PADDING.top, parseFloat(room.top) + NAME, parseFloat(room.bottom));
  // The same on both sides, so that zooming in on something keeps it in the middle. In a low
  // map, the network gets half the height, even if something floats over its edge.
  const both = Math.min(needed, Math.max(height * 0.25, (height - ENOUGH) / 2));
  return { ...PADDING, top: both, bottom: both };
}

/** Show these points, closer or farther by a factor. Without points, only the zoom changes. */
export function lookAt(
  map: MapLibre,
  points: [number, number][],
  factor?: number | null,
  padding = PADDING,
) {
  const [xs, ys] = [points.map(([x]) => x), points.map(([, y]) => y)];
  const camera = points.length
    ? map.cameraForBounds(
        [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)],
        { padding, maxZoom: 9 },
      )
    : undefined;
  // At once, because the next request may zoom on from here.
  map.jumpTo({
    center: camera?.center ?? map.getCenter(),
    zoom: (camera?.zoom ?? map.getZoom()) + Math.log2(factor ?? 1),
  });
}
