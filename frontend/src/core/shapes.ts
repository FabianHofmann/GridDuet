import { useEffect } from "react";
import { create } from "zustand";
import { callAction } from "./api";
import { useDrawnChanges } from "./changes";
import { chooseFile } from "./chooseFile";
import { INPUT_METRICS, type GetShapesArgs, type ShapeFile, type Shapes } from "./generated";
import { EVERYTHING, inputsVersion, showError, useStore } from "./store";

/** One colour for each `layer`, another one for each `shape`, or a metric. */
export type ShapeColors = NonNullable<GetShapesArgs["colors"]>;

interface Look {
  /** The layers to draw, or null for all. */
  layers: string[] | null;
  colors: ShapeColors;
}
const START: Look = { layers: null, colors: "layer" };

/** How the user wants to see the shapes of each network. */
const useLook = create<Record<number, Look>>(() => ({}));

/** Draw other layers, or other colours. What is not given stays. */
export function drawShapes({ layers, colors }: { layers?: string[] | null; colors?: ShapeColors | null }) {
  const network = useStore.getState().session!.network.id;
  const now = useLook.getState()[network] ?? START;
  useLook.setState({ [network]: { layers: layers ?? now.layers, colors: colors ?? now.colors } });
}

/** Also draw this layer, if the user has chosen some of them. */
export function drawLayer(layer: string) {
  const { layers } = useLook.getState()[useStore.getState().session!.network.id] ?? START;
  if (layers) drawShapes({ layers: [...new Set([...layers, layer])] });
}

/** A file with shapes that the user has chosen, while a dialog asks what they stand for. */
export interface OpenShapeFile {
  /** The id of the network that `found` is about. */
  network: number;
  /** Without its ending. */
  name: string;
  geojson: string;
  found: ShapeFile;
}
export const useShapeFile = create<{ open: OpenShapeFile | null }>(() => ({ open: null }));

/** Let the user choose a GeoJSON file, and open the dialog that imports it. */
export async function chooseShapes() {
  const file = await chooseFile(".geojson,.json,application/geo+json");
  if (!file) return;
  try {
    const geojson = await file.text();
    const network = useStore.getState().session!.network.id;
    const found = await callAction("read_geojson", { geojson });
    useShapeFile.setState({ open: { network, name: file.name.replace(/\.(geo)?json$/i, ""), geojson, found } });
  } catch (error) {
    showError(error);
  }
}

/** The id of the network for which a dialog asks how to create areas around the buses. */
export const useNewAreas = create<{ network: number | null }>(() => ({ network: null }));

export const createAreas = () => useNewAreas.setState({ network: useStore.getState().session!.network.id });

const isMetric = (colors: ShapeColors) => colors !== "layer" && colors !== "shape";

/** Whether the colours come from the last run. */
export const isOfResults = (colors: ShapeColors) => isMetric(colors) && !INPUT_METRICS.includes(colors);

const useLoaded = create<{ found: Shapes | null; network: number | null; colors: ShapeColors }>(
  () => ({ found: null, network: null, colors: "layer" }),
);
/** What was asked for last, so that several views ask once. */
let asked: string | null = null;
let users = 0;

/** The shapes of the network and how to draw them, or null if it has none. */
export function useShapes(withResults: boolean) {
  const network = useStore((s) => s.session!.network.id);
  const hasShapes = useStore((s) => (s.session!.network.other_components.Shape ?? 0) > 0);
  const look = useLook((s) => s[network] ?? START);
  // While a comparison is drawn, its colours are those of the buses and lines.
  const isComparing = useDrawnChanges(withResults) !== null;
  // The map of the inputs shows no results.
  const isHidden = isMetric(look.colors) && (isComparing || (isOfResults(look.colors) && !withResults));
  const colors = isHidden ? "layer" : look.colors;
  const version = useStore(({ session }) => {
    const { parts, results } = session!;
    const shown = [network, inputsVersion(session!), parts.period, colors];
    return JSON.stringify([...shown, withResults, results?.id ?? null]);
  });
  const loaded = useLoaded();
  useEffect(() => {
    users += 1;
    return () => {
      users -= 1;
      // The next one may belong to another server, after the connection was lost.
      if (users === 0) asked = null;
    };
  }, []);
  useEffect(() => {
    if (!hasShapes || asked === version) return;
    asked = version;
    callAction("get_shapes", { colors, limit: EVERYTHING, with_geometry: true })
      .then((found) => asked === version && useLoaded.setState({ found, network, colors }))
      .catch(showError);
  }, [hasShapes, version]);
  if (!hasShapes || loaded.network !== network || !loaded.found) return null;
  const { found } = loaded;
  const layers = found.layers.filter(({ name }) => look.layers?.includes(name) ?? true);
  // The colours that are loaded, because the values belong to them.
  return { found, layers, colors: loaded.colors, wanted: colors, isComparing };
}
