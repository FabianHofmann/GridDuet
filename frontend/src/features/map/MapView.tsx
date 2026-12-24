import type { PickingInfo } from "@deck.gl/core";
import { LineLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { Map as MapLibre, NavigationControl, setWorkerUrl } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { useEffect, useMemo, useRef } from "react";
import { ACCENT, TYPE_COLORS, loadingColor } from "../../core/colors";
import { CATALOGUE, isAttached, isBranch } from "../../core/catalogue";
import type { Item, Ref } from "../../core/generated";
import { loadingByName, sameRef, select, useStore } from "../../core/store";
import "./map.css";

setWorkerUrl(workerUrl);

const BASEMAP = "https://tiles.openfreemap.org/styles/positron";
const BLANK = {
  version: 8 as const,
  sources: {},
  layers: [
    { id: "background", type: "background" as const, paint: { "background-color": "#f3f3f3" } },
  ],
};

interface Placed {
  item: Item;
  position: [number, number];
  offset: [number, number];
}

function place(items: Item[]) {
  const position = new Map<string, [number, number]>();
  const placed: Placed[] = [];
  const count = new Map<string, number>();
  for (const item of items)
    if (item.type === "Bus")
      position.set(item.name, [Number(item.values.x ?? 0), Number(item.values.y ?? 0)]);
  for (const item of items) {
    const bus = String(item.values.bus ?? "");
    const at = position.get(bus);
    if (!isAttached(item.type) || !at) continue;
    const index = count.get(bus) ?? 0;
    count.set(bus, index + 1);
    placed.push({ item, position: at, offset: [20 + index * 22, 0] });
  }
  return { position, placed };
}

export default function MapView() {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre>(null);
  const overlay = useRef<MapboxOverlay>(null);
  const fitted = useRef("");
  const items = useStore((s) => s.items);
  const results = useStore((s) => s.results);
  const network = useStore((s) => s.itemsOf);
  const selection = useStore((s) => s.session!.selection);
  const { position, placed } = useMemo(() => place(items), [items]);

  useEffect(() => {
    const view = new MapLibre({
      container: container.current!,
      style: BLANK,
      center: [10, 51],
      zoom: 4.5,
      attributionControl: { compact: true },
    });
    const layers = new MapboxOverlay({
      layers: [],
      onClick: (info: PickingInfo<Item | Placed>, event) => {
        const picked = info.object && ("item" in info.object ? info.object.item : info.object);
        const { ctrlKey, metaKey } = event.srcEvent as MouseEvent;
        select(picked ?? null, ctrlKey || metaKey);
      },
      getTooltip: ({ object }: PickingInfo<Item | Placed>) => {
        if (!object) return null;
        const item = "item" in object ? object.item : object;
        return `${item.type} ${item.name}`;
      },
    });
    const stop = new AbortController();
    view.addControl(new NavigationControl({ showCompass: false }));
    view.addControl(layers);
    fetch(BASEMAP, { signal: stop.signal })
      .then((response) => {
        if (response.ok) view.setStyle(BASEMAP);
      })
      .catch(() => undefined);
    map.current = view;
    overlay.current = layers;
    fitted.current = "";
    return () => {
      stop.abort();
      view.remove();
    };
  }, []);

  useEffect(() => {
    const loading = loadingByName(results);
    const selected = (ref: Ref) => selection.some((other) => sameRef(other, ref));
    const buses = items.filter((i) => i.type === "Bus");
    const lines = items.filter((i) => isBranch(i.type));
    const at = (bus: unknown) => position.get(String(bus)) ?? ([0, 0] as [number, number]);
    const updateTriggers = { getColor: results, getWidth: selection };

    overlay.current?.setProps({
      layers: [
        new LineLayer<Item>({
          id: "selected-lines",
          data: lines.filter(selected),
          widthUnits: "pixels",
          getSourcePosition: (l) => at(l.values.bus0),
          getTargetPosition: (l) => at(l.values.bus1),
          getColor: [...ACCENT, 90],
          getWidth: 14,
        }),
        new LineLayer<Item>({
          id: "lines",
          data: lines,
          pickable: true,
          widthUnits: "pixels",
          getSourcePosition: (l) => at(l.values.bus0),
          getTargetPosition: (l) => at(l.values.bus1),
          getColor: (l) => loadingColor(loading.get(l.name)),
          getWidth: (l) => (selected(l) ? 7 : 4),
          updateTriggers,
        }),
        new ScatterplotLayer<Item>({
          id: "buses",
          data: buses,
          pickable: true,
          radiusUnits: "pixels",
          lineWidthUnits: "pixels",
          stroked: true,
          getPosition: (b) => at(b.name),
          getRadius: (b) => (selected(b) ? 11 : 8),
          getFillColor: (b) => (selected(b) ? ACCENT : TYPE_COLORS.Bus),
          getLineColor: [255, 255, 255],
          getLineWidth: 2,
          updateTriggers: { getFillColor: selection, getRadius: selection },
        }),
        new TextLayer<Item>({
          id: "names",
          data: buses,
          getPosition: (b) => at(b.name),
          getText: (b) => b.name,
          getSize: 13,
          getColor: [44, 37, 33],
          getPixelOffset: [0, -20],
          characterSet: "auto",
          fontFamily: "Figtree Variable, system-ui, sans-serif",
          background: true,
          getBackgroundColor: [255, 255, 255, 215],
          backgroundPadding: [3, 1],
        }),
        new TextLayer<Placed>({
          id: "assets",
          data: placed,
          pickable: true,
          getPosition: (a) => a.position,
          getPixelOffset: (a) => a.offset,
          getText: (a) => CATALOGUE[a.item.type].symbol,
          getSize: 12,
          getColor: [255, 255, 255],
          fontFamily: "Figtree Variable, system-ui, sans-serif",
          fontWeight: 700,
          background: true,
          backgroundPadding: [5, 2],
          getBackgroundColor: (a) => TYPE_COLORS[a.item.type],
          getBorderColor: (a) => (selected(a.item) ? ACCENT : [255, 255, 255]),
          getBorderWidth: (a) => (selected(a.item) ? 3 : 1),
          updateTriggers: { getBorderColor: selection, getBorderWidth: selection },
        }),
      ],
    });
  }, [items, results, selection, position, placed]);

  useEffect(() => {
    const points = [...position.values()];
    if (points.length === 0) fitted.current = "";
    if (points.length === 0 || fitted.current === network) return;
    fitted.current = network;
    const xs = points.map((p) => p[0]);
    const ys = points.map((p) => p[1]);
    const box: [number, number, number, number] = [
      Math.min(...xs),
      Math.max(-85, Math.min(...ys)),
      Math.max(...xs),
      Math.min(85, Math.max(...ys)),
    ];
    map.current?.fitBounds(box, { padding: 60, maxZoom: 9, animate: false });
  }, [position, network]);

  return (
    <section className="view" aria-label="Map">
      <div ref={container} className="map" />
    </section>
  );
}
