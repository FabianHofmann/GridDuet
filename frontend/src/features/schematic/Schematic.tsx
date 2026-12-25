import {
  Background,
  ConnectionMode,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  useViewportStore,
  type Edge,
  type Node,
  type NodeProps,
  type Viewport,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type RefObject,
} from "react";
import {
  CATALOGUE,
  connections,
  grouped,
  isAttached,
  isBranch,
  parallel,
  type Connection,
} from "../../core/catalogue";
import { ACCENT, FADED, KIND_COLORS, branchColor, css } from "../../core/colors";
import type { Item, Ref } from "../../core/generated";
import { busesOf } from "../../core/look";
import { useRequest } from "../../core/opened";
import { keep, recall } from "../../core/kept";
import { useFlows } from "../../core/moment";
import type { PanelProps } from "../../core/panels";
import { draftBuses, pick, startDraft } from "../../core/draft";
import { useDrawn } from "../../core/drawn";
import { refKey, type Kinds } from "../../core/preview";
import { sameRef, useStore } from "../../core/store";
import { TypeDot } from "../../ui/TypeDot";
import { arrange, WIDTH, type Positions } from "./layout";
import "./schematic.css";

type BusNode = Node<{ bus: Item; assets: Item[]; kinds: Kinds }, "bus">;
type BranchEdge = Edge<{ item: Item }>;
interface Network {
  buses: Item[];
  branches: Connection[];
  assets: Map<string, Item[]>;
  /** What the agent proposes to do with each component. */
  kinds: Kinds;
}

/** Below this zoom, text is too small to read and buses are plain blocks. */
const FAR = 0.3;
const MOST_ASSETS = 8;
/** Between two buses that the agent puts side by side. */
const GAP = 70;
/** Where branches meet a bus, from its middle. Parallel branches use one each. */
const PORTS = [0, -26, 26, -52, 52, -78, 78];
const shown = (assets: Item[]) => grouped(assets, MOST_ASSETS);
const height = (assets: Item[] = []) => 34 + shown(assets).length * 26;

/** Whether what is not selected fades. */
const Fading = createContext(false);
/** Whether a bus stands for everything at it, as in the numbers of the results. */
const Together = createContext(false);

function BusCard({ data: { bus, assets, kinds } }: NodeProps<BusNode>) {
  const far = useViewportStore((s) => s.transform[2] < FAR);
  // A plain text, so that only the cards with a change are drawn again.
  const chosen = useStore((s) =>
    s
      .session!.selection.filter((ref) => [bus, ...assets].some((item) => sameRef(item, ref)))
      .map((ref) => `${ref.type}/${ref.name}`)
      .join("\n"),
  ).split("\n");
  const isDrafted = useStore((s) => draftBuses(s.draft).includes(bus.name));
  const selected = (items: Ref[]) =>
    items.some((item) => chosen.includes(`${item.type}/${item.name}`));
  /** The kind that all of these share. */
  const proposed = (items: Ref[]) => {
    const found = new Set(items.map((item) => kinds.get(refKey(item))));
    return found.size === 1 ? [...found][0] : "changed";
  };
  const isFading = useContext(Fading);
  const isTogether = useContext(Together);
  /** The selection keeps its colours, and so does what the agent proposes. */
  const faded = (items: Ref[]) =>
    isFading &&
    !selected(isTogether ? [bus, ...items] : items) &&
    !items.some((item) => kinds.has(refKey(item)));
  const size = { width: WIDTH, height: height(assets) };

  return (
    <div
      className="bus-card"
      style={size}
      data-proposed={proposed([bus])}
      data-selected={far && chosen[0] !== ""}
      data-drafted={far && isDrafted}
      data-faded={faded([bus, ...assets])}
    >
      {PORTS.map((shift, port) => (
        <Handle
          key={shift}
          id={`in${port}`}
          type="target"
          position={Position.Top}
          style={{ left: WIDTH / 2 + shift }}
        />
      ))}
      {far ? (
        <div className="far-name">{bus.name}</div>
      ) : (
        <>
          <div
            className="busbar"
            data-selected={selected([bus])}
            data-drafted={isDrafted}
            data-proposed={proposed([bus])}
            data-faded={faded([bus])}
          >
            {bus.name}
          </div>
          {shown(assets).map(({ type, items }) => (
            <button
              data-agent="select"
              key={type + items[0]!.name}
              className="asset nodrag"
              data-selected={selected(items)}
              data-proposed={proposed(items)}
              data-faded={faded(items)}
              onClick={(e) => {
                e.stopPropagation();
                pick(items, e.ctrlKey || e.metaKey, bus);
              }}
            >
              <TypeDot type={type} symbol />{" "}
              {items.length > 1
                ? `${items.length} ${CATALOGUE[type].plural.replaceAll("_", " ")}`
                : items[0]!.name}
            </button>
          ))}
        </>
      )}
      {PORTS.map((shift, port) => (
        <Handle
          key={shift}
          id={`out${port}`}
          type="source"
          position={Position.Bottom}
          style={{ left: WIDTH / 2 + shift }}
        />
      ))}
    </div>
  );
}

const nodeTypes = { bus: BusCard };

function toNodes(
  { buses, assets, kinds }: Network,
  positions: Positions,
  placed: Positions = {},
): BusNode[] {
  return buses
    .filter((bus) => positions[bus.name])
    .map((bus) => {
      const own = assets.get(bus.name) ?? [];
      const [middle, bottom] = [WIDTH / 2, height(own)];
      return {
        id: bus.name,
        type: "bus",
        position: placed[bus.name] ?? positions[bus.name]!,
        data: { bus, assets: own, kinds },
        // With these, buses and branches can be drawn before the page has measured them.
        width: WIDTH,
        height: bottom,
        measured: { width: WIDTH, height: bottom },
        handles: PORTS.flatMap((shift, port) => {
          const place = { x: middle + shift, width: 1, height: 1 };
          return [
            { ...place, id: `in${port}`, type: "target" as const, position: Position.Top, y: 0 },
            {
              ...place,
              id: `out${port}`,
              type: "source" as const,
              position: Position.Bottom,
              y: bottom,
            },
          ];
        }),
      };
    });
}

export default function Schematic({ withResults = false }: PanelProps) {
  const { items, kinds, carriers } = useDrawn(!withResults);
  /** Each choice of energy carriers has its own layout. */
  const choice = carriers ? JSON.stringify(carriers) : "";
  const itemsOf = useStore((s) => s.itemsOf);
  const [layout, setLayout] = useState<Layout>();

  const network = useMemo<Network>(() => {
    const buses = items.filter((i) => i.type === "Bus");
    const names = new Set(buses.map(({ name }) => name));
    return {
      buses,
      branches: items
        .filter((i) => isBranch(i.type))
        .flatMap(connections)
        .filter(({ from, to }) => names.has(from) && names.has(to)),
      assets: Map.groupBy(
        items.filter((i) => isAttached(i.type)),
        (item) => String(item.values.bus),
      ),
      kinds,
    };
  }, [items, kinds]);

  const { buses, branches, assets } = network;
  const topology = JSON.stringify([
    itemsOf,
    choice,
    buses.map((bus) => [bus.name, height(assets.get(bus.name)), bus.values.x, bus.values.y]),
    branches.map(({ id, from, to }) => [id, from, to]),
  ]);
  useEffect(() => {
    let current = true;
    void arrange(buses, branches, (bus) => height(assets.get(bus.name))).then(
      (positions) => current && setLayout({ of: itemsOf, choice, network, positions }),
    );
    return () => {
      current = false;
    };
  }, [topology]);

  // Until the buses have their new places, the old drawing stays. To draw a large network
  // takes seconds, so do it once.
  const isArranged = layout?.choice === choice;
  const isEmpty = !layout || Object.keys(layout.positions).length === 0;
  return (
    <section className="view" aria-label="Schematic">
      {/* The key makes another network or choice start with a view of all its buses. */}
      <ReactFlowProvider key={`${layout?.of} ${isEmpty} ${layout?.choice}`}>
        <Canvas
          of={layout?.of ?? null}
          choice={layout?.choice ?? ""}
          isArranged={isArranged}
          network={layout && !isArranged ? layout.network : network}
          positions={layout?.positions ?? {}}
          withResults={withResults}
        />
      </ReactFlowProvider>
    </section>
  );
}

/** Where the buses are, for one network and one choice of energy carriers. */
interface Layout {
  of: number | null;
  choice: string;
  network: Network;
  positions: Positions;
}

interface CanvasProps {
  /** The id of the network, for which the canvas remembers what the user did. */
  of: number | null;
  /** The energy carriers of the layout, for which it remembers that, too. */
  choice: string;
  /** False while a layout for another choice is on its way. */
  isArranged: boolean;
  network: Network;
  positions: Positions;
  withResults: boolean;
}

function Canvas({ of, choice, isArranged, network, positions, withResults }: CanvasProps) {
  const { flows, moment } = useFlows(withResults);
  const selection = useStore((s) => s.session!.selection);
  const isDrafting = useStore((s) => s.draft !== null);
  // Nothing fades if no part of the selection is drawn, or while something new is drawn.
  const isFading = useMemo(() => {
    const { buses, branches, assets } = network;
    const chosen = new Set(selection.map(refKey));
    const isDrawn = (item: Item) => chosen.has(refKey(item));
    return (
      !isDrafting &&
      chosen.size > 0 &&
      (buses.some(isDrawn) ||
        branches.some(({ item }) => isDrawn(item)) ||
        // Without its bus, a component is not drawn.
        buses.some(({ name }) => assets.get(name)?.some(isDrawn)))
    );
  }, [network, selection, isDrafting]);
  // Branches keep their width on the screen when far away. In steps, to draw them rarely.
  const scale = useViewportStore(({ transform: [, , zoom] }) =>
    zoom < FAR ? 2 ** Math.round(Math.log2(zoom)) : 1,
  );
  const far = scale < 1;
  const places = `placed buses ${choice}`;
  /** Where the user has put buses. */
  const placed = useRef<Positions>(recall(places, of) ?? {});
  const [nodes, setNodes] = useState(() => toNodes(network, positions, placed.current));
  const place = (name: string, position: { x: number; y: number }) => {
    placed.current[name] = position;
    keep(places, of, placed.current);
    setNodes(toNodes(network, positions, placed.current));
  };
  const viewport = `${withResults ? "schematic with results" : "schematic"} ${choice}`;

  useEffect(
    () => setNodes(toNodes(network, positions, placed.current)),
    [network, positions],
  );

  const edges = useMemo<BranchEdge[]>(() => {
    const chosen = new Set(selection.map(refKey));
    const isAtChosen = (bus: string) => withResults && chosen.has(refKey({ type: "Bus", name: bus }));
    const siblings = parallel(network.branches);
    return network.branches.map((branch) => {
      const { id, item, from, to } = branch;
      const port = siblings(branch).indexOf(branch) % PORTS.length;
      const flow = flows.get(item.name);
      const kind = network.kinds.get(refKey(item));
      const color = css(kind ? KIND_COLORS[kind] : branchColor(item.type, flow?.loading));
      const selected = chosen.has(refKey(item));
      // Branches leave a bus at the bottom, so the upper bus comes first.
      const upwards = (positions[from]?.y ?? 0) > (positions[to]?.y ?? 0);
      // Links have a direction. Other branches have one at a moment, if power flows.
      const power = moment ? (flow?.power ?? 0) : 0;
      const isDirected = moment ? power !== 0 : CATALOGUE[item.type].capacity === "p_nom";
      const isReversed = upwards !== power < 0;
      const arrow =
        isDirected && !far
          ? { [isReversed ? "markerStart" : "markerEnd"]: { type: MarkerType.ArrowClosed, color } }
          : {};
      return {
        id,
        source: upwards ? to : from,
        target: upwards ? from : to,
        sourceHandle: `out${port}`,
        targetHandle: `in${port}`,
        data: { item },
        ariaLabel: `${item.type} ${item.name}${kind ? `, ${kind} by the agent` : ""}`,
        interactionWidth: 16 / scale,
        ...arrow,
        style: {
          stroke: color,
          strokeDasharray: kind && kind !== "changed" ? `${7 / scale} ${5 / scale}` : undefined,
          opacity: isFading && !selected && !kind && !isAtChosen(from) && !isAtChosen(to) ? FADED : undefined,
          strokeWidth: (selected ? 5 : far ? 1.5 : 3) / scale,
        },
      };
    });
  }, [network, positions, flows, moment, selection, isFading, withResults, far, scale]);

  const [before] = useState(() => recall<Viewport>(viewport, of));
  const moved = useRef(before !== undefined);
  const start = useRef<string>(null);
  /** The buses inside the box that the user draws. */
  const boxed = useRef<Item[]>([]);
  return (
    <Together value={withResults}>
    <Fading value={isFading}>
      <ReactFlow
        data-agent="select look_at place_in_schematic create_components"
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={(changes) => setNodes((old) => changes.applyTo(old))}
        onNodeDragStop={(_, node) => {
          placed.current[node.id] = node.position;
          keep(places, of, placed.current);
        }}
        onNodeClick={(e, node) => pick([node.data.bus], e.ctrlKey || e.metaKey)}
        onEdgeClick={(e, edge) => pick([edge.data!.item], e.ctrlKey || e.metaKey)}
        onPaneClick={() => pick([], false)}
        onMoveStart={(event) => {
          if (event) moved.current = true;
        }}
        onMoveEnd={(_, now) => {
          if (moved.current) keep(viewport, of, now);
        }}
        nodesConnectable={!far && !withResults}
        connectionMode={ConnectionMode.Loose}
        connectionLineStyle={{ stroke: css(ACCENT), strokeWidth: 3 }}
        onConnectStart={(_, { nodeId }) => {
          start.current = nodeId;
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
          boxed.current = nodes.map((node) => (node as BusNode).data.bus);
        }}
        onSelectionEnd={(e) => {
          pick(boxed.current, e.ctrlKey || e.metaKey);
          // The library marks what is inside a box by itself. The selection does that here.
          setNodes((old) => old.map((node) => ({ ...node, selected: false })));
        }}
        onlyRenderVisibleElements
        fitView={!before}
        defaultViewport={before}
        minZoom={0.01}
      >
        <Background />
        <Controls data-agent="look_at.zoom" showInteractive={false} />
        <KeepFitted moved={moved} />
        <FollowSelection network={network} />
        {isArranged && nodes.length > 0 && <FollowAgent network={network} moved={moved} placed={placed} onPlace={place} />}
      </ReactFlow>
    </Fading>
    </Together>
  );
}

/** Dragging from bus to bus makes a line, unless another branch was started. */
function drawnType() {
  const type = useStore.getState().draft?.type;
  return type && isBranch(type) ? type : "Line";
}

/** Show the whole network in a panel of another size, unless the user has moved it. */
function KeepFitted({ moved }: { moved: RefObject<boolean> }) {
  const area = useViewportStore((s) => `${s.width} ${s.height}`);
  const { fitView } = useReactFlow();
  useEffect(() => {
    if (!moved.current) void fitView();
  }, [area]);
  return null;
}

/** Do what the agent asks for: show components, or move a bus. */
function FollowAgent(props: {
  network: Network;
  moved: RefObject<boolean>;
  placed: RefObject<Positions>;
  onPlace: (name: string, position: { x: number; y: number }) => void;
}) {
  const { network, moved, placed, onPlace } = props;
  const { fitView, getNode, getZoom, zoomTo } = useReactFlow<BusNode>();
  useRequest(
    "look_at",
    async ({ components, zoom }) => {
      const items = [...network.buses, ...network.branches.map(({ item }) => item)];
      const names = busesOf([...items, ...[...network.assets.values()].flat()], components ?? []);
      moved.current = Boolean(components?.length || zoom);
      if (names.length > 0) await fitView({ nodes: names.map((id) => ({ id })), maxZoom: 1.5 });
      else if (!moved.current) await fitView();
      if (zoom) await zoomTo(getZoom() * zoom);
    },
    { accepts: ({ drawing }) => !drawing || drawing === "schematic" },
  );
  useRequest("place_in_schematic", ({ bus, side, beside }) => {
    const [node, other] = [getNode(bus), getNode(beside)];
    if (!node || !other) return;
    // One that was moved a moment ago is not drawn there yet.
    const { x, y } = placed.current[beside] ?? other.position;
    const [mine, its] = [node, other].map(({ height }) => height ?? 0) as [number, number];
    const places = {
      "left of": { x: x - WIDTH - GAP, y },
      "right of": { x: x + WIDTH + GAP, y },
      above: { x, y: y - mine - GAP },
      below: { x, y: y + its + GAP },
    };
    onPlace(bus, places[side]);
  });
  return null;
}

/** Bring a component into view that was selected elsewhere. */
function FollowSelection({ network }: { network: Network }) {
  const selection = useStore((s) => s.session!.selection);
  const { getNode, getViewport, setCenter } = useReactFlow<BusNode>();
  const area = useViewportStore((s) => `${s.width} ${s.height}`);
  const only = selection.length === 1 ? selection[0]! : null;

  useEffect(() => {
    if (!only) return;
    const branch = network.branches.find(({ item }) => sameRef(item, only));
    const owner = [...network.assets].find(([, own]) => own.some((item) => sameRef(item, only)));
    const node = getNode(branch?.from ?? owner?.[0] ?? (only.type === "Bus" ? only.name : ""));
    if (!node) return;
    const { x, y, zoom } = getViewport();
    const [width, height] = area.split(" ").map(Number) as [number, number];
    const center = { x: node.position.x + WIDTH / 2, y: node.position.y + 20 };
    const at = { x: center.x * zoom + x, y: center.y * zoom + y };
    if (at.x < 0 || at.y < 0 || at.x > width || at.y > height)
      void setCenter(center.x, center.y, { zoom, duration: 300 });
  }, [only?.type, only?.name]);
  return null;
}
