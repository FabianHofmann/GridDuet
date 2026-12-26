import { Map as MapLibre, NavigationControl, setWorkerUrl, type Point } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";

setWorkerUrl(workerUrl);

const BASEMAP = "https://tiles.openfreemap.org/styles/positron";
const BLANK = {
  version: 8 as const,
  sources: {},
  layers: [
    { id: "background", type: "background" as const, paint: { "background-color": "#f3f3f3" } },
  ],
};

type OnBox = (from: Point, to: Point, event: MouseEvent) => void;

/** A map that cannot be turned. Without internet its background stays plain. */
export function createMap(container: HTMLElement, onBox?: OnBox) {
  const map = new MapLibre({
    container,
    style: BLANK,
    center: [10, 51],
    zoom: 4.5,
    dragRotate: false,
    touchPitch: false,
    boxZoom: onBox ? { boxZoomEnd: (_, from, to, event) => onBox(from, to, event) } : false,
    attributionControl: { compact: true },
  });
  map.touchZoomRotate.disableRotation();
  map.keyboard.disableRotation();
  map.addControl(new NavigationControl({ showCompass: false }), "bottom-left");
  const stop = new AbortController();
  fetch(BASEMAP, { signal: stop.signal })
    .then((response) => {
      if (response.ok) map.setStyle(BASEMAP);
    })
    .catch(() => undefined);
  const remove = () => {
    stop.abort();
    map.remove();
  };
  return { map, remove };
}

export type Padding = Record<"top" | "right" | "bottom" | "left", number>;
const PADDING: Padding = { top: 60, bottom: 60, left: 90, right: 90 };
/** The name of a bus is above it. */
const NAME = 24;

/** The space around what is shown, clear of what floats over the map, see `useRoom`. */
export function paddingOf(room: { top: string; bottom: string }, height: number): Padding {
  const needed = Math.max(PADDING.top, parseFloat(room.top) + NAME, parseFloat(room.bottom));
  // The same on both sides, so that zooming in on something keeps it in the middle. In a low
  // map, something has to be left between both, or it would not move at all.
  const both = Math.min(height * 0.45, needed);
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
