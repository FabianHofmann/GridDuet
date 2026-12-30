import {
  Background,
  ConnectionMode,
  Controls,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  useViewportStore,
  type FitViewOptions,
  type Viewport,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { isBranch, type Element } from "../../core/catalogue";
import { useDrawnChanges } from "../../core/changes";
import { css, palette } from "../../core/colors";
import { keep, recall } from "../../core/kept";
import { useFlows } from "../../core/moment";
import type { PanelProps } from "../../core/panels";
import { pick, pickDrawn, startDraft } from "../../core/draft";
import { useDrawn } from "../../core/drawn";
import { refKey } from "../../core/preview";
import { reuse } from "../../core/reuse";
import { useStore } from "../../core/store";
import { useRoom } from "../../ui/room";
import { arrange, type Arranged, type Positions } from "./layout";
import {
  type BranchEdge,
  type BusNode,
  FAR,
  type Network,
  asStyle,
  elementOf,
  height,
  idOf,
  placeKeys,
  toNodes,
} from "./network";
import { CLICKS, onKeyOf } from "./clicks";
import { Changed, Exchanges, Fading, Far, Together, nodeTypes } from "./cards";
import { FollowAgent, FollowSelection, KeepFitted, useSteadyView } from "./following";
import { edgeTypes, useBranches } from "./branches";
import { FarBranches } from "./FarBranches";
import "./schematic.css";

export default function Schematic({ withResults = false }: PanelProps) {
  const { drawing, kinds, carriers } = useDrawn(!withResults);
  /** Each choice of energy carriers has its own layout. */
  const choice = carriers ? JSON.stringify(carriers) : "";
  const itemsOf = useStore((s) => s.itemsOf);
  const [layout, setLayout] = useState<Layout>();

  const network = useMemo<Network>(() => ({ drawing, kinds }), [drawing, kinds]);
  const { spots, links, at, frames } = drawing;
  const topology = JSON.stringify([
    itemsOf,
    choice,
    spots.map(({ id, element: { type, items } }) => [
      id,
      height(at.get(id)),
      ...(type === "Bus" ? [items[0]!.values.x, items[0]!.values.y] : []),
    ]),
    links.map(({ id, from, to }) => [id, from, to]),
    frames.map(({ id, inside }) => [id, inside]),
  ]);
  useEffect(() => {
    let current = true;
    void arrange(drawing, (id) => height(at.get(id))).then(
      (arranged) => current && setLayout({ of: itemsOf, choice, network, arranged }),
    );
    return () => {
      current = false;
    };
  }, [topology]);

  // Until the buses have their new places, the old drawing stays. To draw a large network
  // takes seconds, so do it once.
  const isArranged = layout?.choice === choice;
  const isEmpty = !layout || Object.keys(layout.arranged.positions).length === 0;
  const section = useRef<HTMLElement>(null);
  const [size, setSize] = useState<{ width: number; height: number }>();
  useLayoutEffect(() => {
    const { clientWidth, clientHeight } = section.current!;
    setSize({ width: clientWidth, height: clientHeight });
  }, []);
  return (
    <section ref={section} className="view" aria-label="Schematic">
      {layout && size && (
        // The key makes another network or choice start with a view of all its buses.
        <Start key={`${layout.of} ${isEmpty} ${layout.choice}`} layout={layout} size={size}>
          <Canvas
            of={layout.of}
            choice={layout.choice}
            isArranged={isArranged}
            network={isArranged ? network : layout.network}
            arranged={layout.arranged}
            withResults={withResults}
          />
        </Start>
      )}
    </section>
  );
}

/**
 * Tells the library at once where the buses are and how much room there is. It would else
 * draw all of a large network from close by first, only to find out that it has to be small.
 */
function Start({ layout, size, children }: { layout: Layout; size: { width: number; height: number }; children: ReactNode }) {
  const [nodes] = useState(() => toNodes(layout.network, layout.arranged));
  return (
    <ReactFlowProvider
      initialNodes={nodes}
      initialWidth={size.width}
      initialHeight={size.height}
      initialMinZoom={MIN_ZOOM}
      fitView={nodes.length > 0}
    >
      {children}
    </ReactFlowProvider>
  );
}

const MIN_ZOOM = 0.01;
/** How much larger than usual the text in the cards can be. */
const MOST_TEXT = 3.4;
const NO_EDGES: BranchEdge[] = [];

/** Where the buses are, for one network and one choice of energy carriers. */
interface Layout {
  of: number | null;
  choice: string;
  network: Network;
  arranged: Arranged;
}

interface CanvasProps {
  /** The id of the network, for which the canvas remembers what the user did. */
  of: number | null;
  /** The energy carriers of the layout, for which it remembers that, too. */
  choice: string;
  /** False while a layout for another choice is on its way. */
  isArranged: boolean;
  network: Network;
  arranged: Arranged;
  withResults: boolean;
}

function Canvas({ of, choice, isArranged, network, arranged, withResults }: CanvasProps) {
  const { drawing } = network;
  const { positions } = arranged;
  const { flows, exchanges, moment } = useFlows(withResults);
  const changed = useDrawnChanges(withResults);
  const selection = useStore((s) => s.session!.selection);
  const isDrafting = useStore((s) => s.draft !== null);
  // Nothing fades if no part of the selection is drawn, or while something new is drawn.
  const isFading = useMemo(() => {
    const chosen = new Set(selection.map(refKey));
    const isDrawn = ({ items }: Element) => items.some((item) => chosen.has(refKey(item)));
    return (
      !isDrafting &&
      chosen.size > 0 &&
      (drawing.spots.some(({ element }) => isDrawn(element)) ||
        drawing.links.some(({ element }) => isDrawn(element)) ||
        // Without its bus, a component is not drawn.
        [...drawing.at.values()].some((elements) => elements.some(isDrawn)))
    );
  }, [network, selection, isDrafting]);
  // Branches keep their width on the screen when far away. In steps, to draw them rarely.
  const scale = useViewportStore(({ transform: [, , zoom] }) =>
    zoom < FAR ? 2 ** Math.round(Math.log2(zoom)) : 1,
  );
  const far = scale < 1;
  // From a bit away, the text grows as far as its line has room, so that one can still read it.
  const text = useViewportStore(({ transform: [, , zoom] }) => Math.min(MOST_TEXT, Math.max(1, Math.ceil(9.5 / zoom) / 10)));
  const places = `placed buses ${choice}`;
  /** Where the user has put buses. */
  const placed = useRef<Positions>(recall(places, of) ?? {});
  const [nodes, setNodes] = useState(() => toNodes(network, arranged, placed.current));
  const placeKey = useMemo(() => placeKeys(drawing), [drawing]);
  const remember = (id: string, position: { x: number; y: number }) => {
    placed.current[placeKey(id)] = position;
    keep(places, of, placed.current);
  };
  const place = (id: string, position: { x: number; y: number }) => {
    remember(id, position);
    setNodes(toNodes(network, arranged, placed.current));
  };
  const viewport = `${withResults ? "schematic with results" : "schematic"} ${choice}`;

  useEffect(
    () => setNodes((old) => reuse(old, toNodes(network, arranged, placed.current), idOf)),
    [network, arranged],
  );

  const edges = useBranches({ network, positions, flows, exchanges, moment, changed, selection, withResults, far });

  const [before] = useState(() => recall<Viewport>(viewport, of));
  /** The library would else begin without any zoom, and draw all of that. */
  const { getViewport } = useReactFlow();
  const [begin] = useState(() => before ?? getViewport());
  const moved = useRef(before !== undefined);
  const start = useRef<string>(null);
  const pressed = useRef<BranchEdge>(null);
  /** The buses and composites inside the box that the user draws. */
  const boxed = useRef<Element[]>([]);
  const canvas = useRef<HTMLDivElement>(null);
  const room = useRoom(canvas);
  /** What is fitted stays clear of what floats over it. */
  const fit = useMemo<FitViewOptions>(() => ({ padding: room }), [room]);
  useSteadyView(drawing, arranged, nodes, moved, fit);
  return (
    <Changed value={changed}>
    <Exchanges value={exchanges}>
    <Together value={withResults}>
    <Fading value={isFading}>
    <Far value={far}>
      <ReactFlow
        ref={canvas}
        style={asStyle({ "--scale": scale, "--text-size": text })}
        data-fading={isFading}
        data-far={far}
        data-agent="select look_at.open_composites place_in_schematic create_components delete_components"
        nodes={nodes}
        edges={far ? NO_EDGES : edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={(changes) => setNodes((old) => changes.applyTo(old))}
        onNodeDragStop={(_, node) => {
          remember(node.id, node.position);
        }}
        {...CLICKS}
        onKeyDownCapture={(e) => {
          const card = (e.target as HTMLElement).closest(".react-flow__node, .react-flow__edge");
          // What is in a card has its own keys.
          if (!card || card !== e.target) return;
          const id = card.getAttribute("data-id");
          const node = nodes.find((node) => node.id === id);
          const element = node ? elementOf(node) : edges.find((edge) => edge.id === id)?.data!.element;
          if (element) onKeyOf([element], e);
        }}
        onPointerDownCapture={() => {
          pressed.current = null;
        }}
        onPaneClick={(e) => {
          if (pressed.current) CLICKS.onEdgeClick(e, pressed.current);
          else pick([], e.ctrlKey || e.metaKey);
        }}
        onMoveStart={(event) => {
          if (event) moved.current = true;
        }}
        onMoveEnd={(_, now) => {
          if (moved.current) keep(viewport, of, now);
        }}
        nodesConnectable={!far && !withResults}
        connectionMode={ConnectionMode.Loose}
        connectionLineStyle={{ stroke: css(palette().accent), strokeWidth: 3 }}
        onConnectStart={(_, { nodeId }) => {
          start.current = nodeId;
          canvas.current!.dataset.connecting = "true";
        }}
        onConnectEnd={() => {
          delete canvas.current!.dataset.connecting;
        }}
        isValidConnection={({ source, target }) => source !== target}
        onConnect={({ source, target }) => {
          // The library orders the ends by the sides of the cards that they touch.
          const from = start.current ?? source;
          startDraft(drawnType(), [from, from === source ? target : source]);
        }}
        deleteKeyCode={null}
        multiSelectionKeyCode={null}
        selectionKeyCode="Shift"
        onSelectionStart={() => {
          boxed.current = [];
        }}
        onSelectionChange={({ nodes }) => {
          boxed.current = nodes.filter((node) => node.type === "bus").map((node) => elementOf(node as BusNode));
        }}
        onSelectionEnd={(e) => {
          pickDrawn(boxed.current, e.ctrlKey || e.metaKey);
          // The library marks what is inside a box by itself. The selection does that here.
          setNodes((old) => old.map((node) => ({ ...node, selected: false })));
        }}
        onlyRenderVisibleElements
        fitView={!before}
        fitViewOptions={fit}
        defaultViewport={begin}
        minZoom={MIN_ZOOM}
      >
        <Background />
        {far && <FarBranches edges={edges} nodes={nodes} pressed={pressed} />}
        <Controls data-agent="look_at.zoom" showInteractive={false} fitViewOptions={fit} />
        <KeepFitted moved={moved} fit={fit} />
        <FollowSelection network={network} />
        {isArranged && nodes.length > 0 && <FollowAgent network={network} moved={moved} fit={fit} placed={placed} onPlace={place} />}
      </ReactFlow>
    </Far>
    </Fading>
    </Together>
    </Exchanges>
    </Changed>
  );
}

/** Dragging from bus to bus makes a line, unless another branch was started. */
function drawnType() {
  const type = useStore.getState().draft?.type;
  return type && isBranch(type) ? type : "Line";
}
