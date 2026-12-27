import {
  Background,
  BezierEdge,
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
  type EdgeProps,
  type FitViewOptions,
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
  type CSSProperties,
  type MouseEvent,
  type RefObject,
} from "react";
import {
  CATALOGUE,
  grouped,
  isBranch,
  parallel,
  type Element,
} from "../../core/catalogue";
import { useDrawnChanges } from "../../core/changes";
import { ACCENT, KIND_COLORS, UNCOMPARED, branchColor, css, isLight } from "../../core/colors";
import type { Exchange, Ref } from "../../core/generated";
import { busesOf } from "../../core/look";
import { useRequest } from "../../core/opened";
import { keep, recall } from "../../core/kept";
import { openMenu } from "../../core/menu";
import { useFlows } from "../../core/moment";
import type { PanelProps } from "../../core/panels";
import { busesAround } from "../../core/composites";
import { onlyGroup } from "../../core/groups";
import { draftBuses, pick, pickDrawn, startDraft } from "../../core/draft";
import { openComposite, useDrawn } from "../../core/drawn";
import { refKey, type Kinds } from "../../core/preview";
import { compositeId, kindOf, type Frame, type Sketch, type Spot } from "../../core/sketch";
import { reuse, useReused } from "../../core/reuse";
import { sameRef, useStore } from "../../core/store";
import { useRoom } from "../../ui/room";
import { inWords, signed, together } from "../../ui/exchange";
import { TypeDot } from "../../ui/TypeDot";
import { arrange, WIDTH, type Arranged, type Positions } from "./layout";
import "./schematic.css";

type BusNode = Node<{ spot: Spot; assets: Element[]; kinds: Kinds }, "bus">;
type FrameNode = Node<{ frame: Frame; kinds: Kinds }, "frame">;
type CardNode = BusNode | FrameNode;
type BranchEdge = Edge<{ element: Element; shift: number }, "branch">;
interface Network {
  drawing: Sketch;
  /** What the agent proposes to do with each component. */
  kinds: Kinds;
}

/** Below this zoom, text is too small to read and buses are plain blocks. */
const FAR = 0.3;
const MOST_ASSETS = 8;
/** Between two buses that the agent puts side by side. */
const GAP = 70;
/** Where branches meet a bus, from its middle. Parallel branches use one place each. */
const PORTS = [0, -26, 26, -52, 52, -78, 78];
/** A length for a branch that is the same at each zoom. */
const onScreen = (pixels: number) => `calc(${pixels}px / var(--scale))`;
const shown = (assets: Element[]) => grouped(assets, MOST_ASSETS);
const height = (assets: Element[] = []) => 34 + shown(assets).length * 26;

/** Whether what is not selected fades. */
const Fading = createContext(false);
/** Whether a bus stands for everything at it, as in the numbers of the results. */
const Together = createContext(false);
/** What the colours say about a bus while the drawing compares two cases. */
const Changed = createContext<ReturnType<typeof useDrawnChanges>>(null);
/** What each composite gives and takes, if the drawing has results. */
const Exchanges = createContext<Map<string, Exchange[]>>(new Map());

/** Values for the style sheet. */
const asStyle = (values: CSSProperties & Record<`--${string}`, string | number>): CSSProperties => values;

/** What is selected, to look it up. All cards ask for it with each change. */
let lookup: { selection: Ref[]; keys: Set<string> } = { selection: [], keys: new Set() };
function keysOf(selection: Ref[]): Set<string> {
  if (lookup.selection !== selection) lookup = { selection, keys: new Set(selection.map(refKey)) };
  return lookup.keys;
}

/** Shows a bus, or a composite between several buses. */
function BusCard({ data: { spot, assets, kinds } }: NodeProps<BusNode>) {
  const { element } = spot;
  const isBus = element.type === "Bus";
  const own = element.items;
  const all = [...own, ...assets.flatMap(({ items }) => items)];
  const far = useViewportStore((s) => s.transform[2] < FAR);
  // A plain text, so that only the cards with a change are drawn again.
  const chosen = useStore((s) => {
    const keys = keysOf(s.session!.selection);
    return all.map(refKey).filter((key) => keys.has(key)).join("\n");
  }).split("\n");
  const isDrafted = useStore((s) => draftBuses(s.draft).includes(spot.id));
  const selected = (items: Ref[]) =>
    items.some((item) => chosen.includes(refKey(item)));
  /** Only some parts of a composite are selected. */
  const partly = (items: Ref[]) =>
    selected(items) && !items.every((item) => chosen.includes(refKey(item)));
  const proposed = (items: Ref[]) => kindOf(items, kinds);
  const isFading = useContext(Fading);
  const isTogether = useContext(Together);
  const exchanges = useContext(Exchanges);
  const changed = useContext(Changed);
  const change = isBus && !isDrafted ? changed?.(element) : null;
  const color = change?.color ?? UNCOMPARED;
  const colored = changed && !isDrafted ? { background: css(color), color: isLight(color) ? "inherit" : undefined } : undefined;
  const exchangeOf = (elements: Element[]) =>
    onlyComposite(elements) ? (exchanges.get(elements[0]!.name) ?? []) : [];
  /** The selection keeps its colours, and so does what the agent proposes. */
  const faded = (items: Ref[]) =>
    isFading &&
    !selected(isTogether ? [...own, ...items] : items) &&
    !items.some((item) => kinds.has(refKey(item)));
  const size = asStyle({ width: WIDTH, height: height(assets), "--height": `${height(assets)}px` });

  return (
    <div
      className="bus-card"
      style={size}
      data-composite={!isBus}
      data-proposed={proposed(own)}
      data-selected={far && chosen[0] !== ""}
      data-drafted={far && isDrafted}
      data-faded={faded(all)}
    >
      <Handle id="in" type="target" position={Position.Top} isConnectable={isBus} />
      {far ? (
        <div className="far-name" style={changed && !isDrafted ? asStyle({ "--fill": css(color), "--text": isLight(color) ? "var(--ink)" : "#fff" }) : undefined}>{element.name}</div>
      ) : (
        <>
          <div
            className="busbar"
            title={change?.text ?? (element.kind && `${element.kind}. Double-click to show its parts`)}
            style={colored}
            data-selected={selected(own)}
            data-partly={partly(own)}
            data-drafted={isDrafted}
            data-proposed={proposed(own)}
            data-faded={faded(own)}
          >
            {!isBus && <TypeDot type={element.type} symbol />}
            {element.name}
          </div>
          {shown(assets).map(({ type, items, elements, text }) => (
            <button
              data-agent="select look_at.open_composites"
              key={type + elements[0]!.name}
              title={
                onlyComposite(elements)
                  ? [`${elements[0]!.kind}. Double-click to show its parts`, ...exchangeOf(elements).map(inWords)].join("\n")
                  : undefined
              }
              className="asset nodrag"
              data-selected={selected(items)}
              data-partly={elements.length === 1 && partly(items)}
              data-proposed={proposed(items)}
              data-faded={faded(items)}
              onClick={(e) => {
                e.stopPropagation();
                pickDrawn(elements, e.ctrlKey || e.metaKey, isBus ? own[0] : undefined);
              }}
              onContextMenu={(e) => {
                e.stopPropagation();
                openMenuOf(elements, e);
              }}
              onDoubleClick={(e) => {
                e.stopPropagation();
                open(elements);
              }}
            >
              <TypeDot type={type} symbol /> <span className="name">{text}</span>
              {exchangeOf(elements).map((exchange) => (
                <small key={exchange.bus}>{signed(exchange)}</small>
              ))}
            </button>
          ))}
        </>
      )}
      <Handle id="out" type="source" position={Position.Bottom} isConnectable={isBus} />
    </div>
  );
}

const onlyComposite = (elements: Element[]) =>
  elements.length === 1 && elements[0]!.type === "Composite";

/** Show the parts of a composite that was clicked twice. */
const open = (elements: Element[]) => {
  if (onlyComposite(elements)) openComposite(elements[0]!.name, true);
};

const openMenuOf = (elements: Element[], event: MouseEvent) =>
  openMenu(event, elements.flatMap(({ items }) => items), () => pickDrawn(elements, false));

/** Around the buses of a composite that is open. */
function FrameCard({ data: { frame, kinds } }: NodeProps<FrameNode>) {
  const { name, kind, items } = frame.element;
  const isFading = useContext(Fading);
  const chosen = useStore((s) => {
    const keys = keysOf(s.session!.selection);
    return items.filter((item) => keys.has(refKey(item))).length;
  });
  return (
    <div
      className="composite-frame"
      data-selected={chosen === items.length}
      data-faded={isFading && chosen === 0}
      data-proposed={kindOf(items, kinds)}
    >
      <header title={kind}>
        <TypeDot type="Composite" symbol /> <span>{name}</span>
        {frame.canFold && (
          <button
            data-agent="look_at.open_composites"
            className="quiet nodrag"
            title="Draw it as one element"
            aria-label={`Fold ${name}`}
            onClick={(e) => {
              e.stopPropagation();
              openComposite(name, false);
            }}
          >
            Fold
          </button>
        )}
      </header>
    </div>
  );
}

/**
 * A branch between the middles of two cards, moved to its own place there. The library could
 * do that with more handles, but those would be most of what a large drawing consists of.
 */
function BranchPath({ data, sourceX, targetX, ...rest }: EdgeProps<BranchEdge>) {
  const shift = data?.shift ?? 0;
  return <BezierEdge {...rest} sourceX={sourceX + shift} targetX={targetX + shift} />;
}

const nodeTypes = { bus: BusCard, frame: FrameCard };
const edgeTypes = { branch: BranchPath };

/** Under which name the canvas remembers where the user has put something. */
const placeKeys = ({ frames }: Sketch) => {
  const frameOf = new Map(frames.flatMap(({ id, inside }) => inside.map((bus) => [bus, id])));
  return (id: string) => (frameOf.has(id) ? `${frameOf.get(id)}\n${id}` : id);
};

function toNodes({ drawing, kinds }: Network, { positions, sizes }: Arranged, placed: Positions = {}): CardNode[] {
  // A frame comes before the cards inside, whose positions count from its corner.
  const frames = drawing.frames.filter(({ id }) => sizes[id] && positions[id]);
  const frameOf = new Map(frames.flatMap(({ id, inside }) => inside.map((bus) => [bus, id])));
  const keyOf = placeKeys(drawing);
  const frameNodes = frames.map((frame): FrameNode => {
    const size = sizes[frame.id]!;
    return {
      id: frame.id,
      type: "frame",
      position: placed[frame.id] ?? positions[frame.id]!,
      data: { frame, kinds },
      // Its title is above the branches, and what is around its cards lets clicks through.
      zIndex: 1,
      style: { pointerEvents: "none" },
      ...size,
      measured: size,
      handles: [],
    };
  });
  const cards = drawing.spots
    .filter(({ id }) => positions[id])
    .map((spot): BusNode => {
      const { id } = spot;
      const own = drawing.at.get(id) ?? [];
      const [middle, bottom] = [WIDTH / 2, height(own)];
      const frame = frameOf.get(id);
      const { x, y } = positions[id]!;
      const corner = frame === undefined ? { x: 0, y: 0 } : positions[frame]!;
      return {
        id,
        type: "bus",
        ...(frame === undefined ? {} : { parentId: frame, extent: "parent" as const }),
        position: placed[keyOf(id)] ?? { x: x - corner.x, y: y - corner.y },
        data: { spot, assets: own, kinds },
        // With these, buses and branches can be drawn before the page has measured them.
        width: WIDTH,
        height: bottom,
        measured: { width: WIDTH, height: bottom },
        handles: [
          { id: "in", type: "target", position: Position.Top, x: middle, y: 0, width: 1, height: 1 },
          { id: "out", type: "source", position: Position.Bottom, x: middle, y: bottom, width: 1, height: 1 },
        ],
      };
    });
  return [...frameNodes, ...cards];
}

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
  return (
    <section className="view" aria-label="Schematic">
      {/* The key makes another network or choice start with a view of all its buses. */}
      <ReactFlowProvider key={`${layout?.of} ${isEmpty} ${layout?.choice}`}>
        <Canvas
          of={layout?.of ?? null}
          choice={layout?.choice ?? ""}
          isArranged={isArranged}
          network={layout && !isArranged ? layout.network : network}
          arranged={layout?.arranged ?? NOWHERE}
          withResults={withResults}
        />
      </ReactFlowProvider>
    </section>
  );
}

const NOWHERE: Arranged = { positions: {}, sizes: {} };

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

  const drawnEdges = useMemo<BranchEdge[]>(() => {
    const chosen = new Set(selection.map(refKey));
    const isAtChosen = (bus: string) => withResults && chosen.has(refKey({ type: "Bus", name: bus }));
    const siblings = parallel(drawing.links);
    return drawing.links.map((branch) => {
      const { id, element, from, to } = branch;
      const { type, name, items } = element;
      const isComposite = type === "Composite";
      const port = siblings(branch).indexOf(branch) % PORTS.length;
      const flow = isComposite ? undefined : flows.get(name);
      const ownId = compositeId(name);
      /** What a composite gives at the other end, or takes from it. */
      const given = isComposite
        ? together(exchanges.get(name)?.filter(({ bus }) => drawing.spotOf(bus) === (from === ownId ? to : from)))
        : undefined;
      const amount = typeof given?.amount === "number" ? given.amount : 0;
      const kind = kindOf(items, network.kinds);
      const change = changed?.(element);
      const color = css(kind ? KIND_COLORS[kind] : changed ? (change?.color ?? UNCOMPARED) : branchColor(type, flow?.loading));
      const selected = items.some((item) => chosen.has(refKey(item)));
      // Branches leave a bus at the bottom, so the upper bus comes first.
      const upwards = (positions[from]?.y ?? 0) > (positions[to]?.y ?? 0);
      // Links have a direction. Other branches have one at a moment, if power flows.
      const power = isComposite ? (from === ownId ? amount : -amount) : moment && !changed ? (flow?.power ?? 0) : 0;
      const isDirected =
        (moment && !changed) || type === "Composite" ? power !== 0 : CATALOGUE[type].capacity === "p_nom";
      const isReversed = upwards !== power < 0;
      const arrow =
        isDirected && !far
          ? { [isReversed ? "markerStart" : "markerEnd"]: { type: MarkerType.ArrowClosed, color } }
          : {};
      return {
        id,
        source: upwards ? to : from,
        target: upwards ? from : to,
        type: "branch",
        data: { element, shift: PORTS[port]! },
        // Below the frames. The library raises it by as much as the cards inside.
        zIndex: -2,
        ariaLabel: `${type} ${name}${kind ? `, ${kind} by the agent` : ""}${change ? `, ${change.text}` : ""}`,
        ...(given && !far ? { label: signed(given), labelShowBg: true, labelBgPadding: [5, 2], labelBgBorderRadius: 5 } : {}),
        ...arrow,
        className: selected || kind || isAtChosen(from) || isAtChosen(to) ? "clear" : "",
        style: {
          stroke: color,
          strokeDasharray: kind && kind !== "changed" ? `${onScreen(7)} ${onScreen(5)}` : undefined,
          strokeWidth: onScreen(selected ? 5 : far ? 1.5 : 3),
        },
      };
    });
  }, [network, positions, flows, exchanges, changed, moment, selection, withResults, far]);
  const edges = useReused(drawnEdges, idOf);

  const [before] = useState(() => recall<Viewport>(viewport, of));
  const moved = useRef(before !== undefined);
  const start = useRef<string>(null);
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
      <ReactFlow
        ref={canvas}
        style={asStyle({ "--scale": scale })}
        data-fading={isFading}
        data-far={far}
        data-agent="select look_at.open_composites place_in_schematic create_components"
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={(changes) => setNodes((old) => changes.applyTo(old))}
        onNodeDragStop={(_, node) => {
          remember(node.id, node.position);
        }}
        {...CLICKS}
        onPaneClick={(e) => pick([], e.ctrlKey || e.metaKey)}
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
        defaultViewport={before}
        minZoom={0.01}
      >
        <Background />
        <Controls data-agent="look_at.zoom" showInteractive={false} fitViewOptions={fit} />
        <KeepFitted moved={moved} fit={fit} />
        <FollowSelection network={network} />
        {isArranged && nodes.length > 0 && <FollowAgent network={network} moved={moved} fit={fit} placed={placed} onPlace={place} />}
      </ReactFlow>
    </Fading>
    </Together>
    </Exchanges>
    </Changed>
  );
}

/** Always the same functions, or the library would render each card and branch with every change. */
const CLICKS = {
  onNodeClick: (e: MouseEvent, node: CardNode) => pickDrawn([elementOf(node)], e.ctrlKey || e.metaKey),
  onNodeDoubleClick: (_: MouseEvent, node: CardNode) => open([elementOf(node)]),
  onNodeContextMenu: (e: MouseEvent, node: CardNode) => openMenuOf([elementOf(node)], e),
  onEdgeContextMenu: (e: MouseEvent, edge: BranchEdge) => openMenuOf([edge.data!.element], e),
  onEdgeClick: (e: MouseEvent, edge: BranchEdge) => pickDrawn([edge.data!.element], e.ctrlKey || e.metaKey),
  onEdgeDoubleClick: (_: MouseEvent, edge: BranchEdge) => open([edge.data!.element]),
};

const idOf = ({ id }: { id: string }) => id;

const elementOf = ({ data }: CardNode): Element => ("spot" in data ? data.spot : data.frame).element;

/** Where to look for a composite in a drawing: at its own card or frame, or else at its bus. */
function placesOf({ spots, frames, spotOf }: Sketch, { name, items }: Element): string[] {
  const id = compositeId(name);
  const own = [...spots, ...frames].some((one) => one.id === id) ? [id] : [];
  return [...own, ...busesAround(items).flatMap((bus) => spotOf(bus) ?? [])];
}

/**
 * Opening or folding a composite makes room for it or closes the gap. It stays where it is on
 * the screen, unless the user has not moved the view, which then shows all again.
 */
function useSteadyView(drawing: Sketch, arranged: Arranged, nodes: CardNode[], moved: RefObject<boolean>, fit: FitViewOptions) {
  const { getInternalNode, getViewport, setViewport, fitView } = useReactFlow<CardNode>();
  const before = useRef({ drawing, arranged });
  /** Where something was before the layout changed. */
  const wanted = useRef<{ id: string; at: { x: number; y: number } } | "all" | null>(null);
  const old = before.current;
  if (old.drawing !== drawing) {
    const elements = [...old.drawing.frames, ...drawing.frames].map(({ element }) => element);
    const toggled = elements.filter(
      ({ name }) => old.drawing.folded.has(name) !== drawing.folded.has(name),
    );
    if (toggled.length > 0) {
      const now = new Set(placesOf(drawing, toggled[0]!));
      const id = placesOf(old.drawing, toggled[0]!).find((place) => now.has(place));
      const at = id && getInternalNode(id)?.internals.positionAbsolute;
      wanted.current = toggled.length === 1 && moved.current && at ? { id, at } : "all";
    }
    before.current = { drawing, arranged: old.arranged };
  }
  useEffect(() => {
    if (before.current.arranged === arranged) return;
    before.current.arranged = arranged;
    const target = wanted.current;
    wanted.current = null;
    if (target === "all") {
      if (!moved.current) void fitView(fit);
    } else if (target) {
      const at = getInternalNode(target.id)?.internals.positionAbsolute;
      const { x, y, zoom } = getViewport();
      if (at) void setViewport({ x: x + (target.at.x - at.x) * zoom, y: y + (target.at.y - at.y) * zoom, zoom });
    }
  }, [nodes]);
}

/** Dragging from bus to bus makes a line, unless another branch was started. */
function drawnType() {
  const type = useStore.getState().draft?.type;
  return type && isBranch(type) ? type : "Line";
}

/** Show the whole network in a panel of another size, unless the user has moved it. */
function KeepFitted({ moved, fit }: { moved: RefObject<boolean>; fit: FitViewOptions }) {
  const area = useViewportStore((s) => `${s.width} ${s.height}`);
  const { fitView } = useReactFlow();
  useEffect(() => {
    if (!moved.current) void fitView(fit);
  }, [area, fit]);
  return null;
}

/** Do what the agent asks for: show components, or move a bus. */
function FollowAgent(props: {
  network: Network;
  moved: RefObject<boolean>;
  fit: FitViewOptions;
  placed: RefObject<Positions>;
  onPlace: (name: string, position: { x: number; y: number }) => void;
}) {
  const { network, moved, fit, placed, onPlace } = props;
  const { fitView, getInternalNode, getZoom, zoomTo } = useReactFlow<CardNode>();
  const { drawing } = network;
  useRequest(
    "look_at",
    async ({ components, zoom }) => {
      const buses = busesOf(drawing.items, components ?? []);
      const names = [...new Set(buses.flatMap((bus) => drawing.spotOf(bus) ?? []))];
      moved.current = Boolean(components?.length || zoom);
      if (names.length > 0) await fitView({ ...fit, nodes: names.map((id) => ({ id })), maxZoom: 1.5 });
      else if (!moved.current) await fitView(fit);
      if (zoom) await zoomTo(getZoom() * zoom);
    },
    { accepts: ({ drawing }) => !drawing || drawing === "schematic" },
  );
  useRequest("place_in_schematic", ({ bus, side, beside }) => {
    /** A bus, or the card or the frame of a composite. */
    const find = (name: string) => getInternalNode(drawing.spotOf(name) ?? compositeId(name));
    const [node, other] = [find(bus), find(beside)];
    if (!node || !other || node === other) return;
    const keyOf = placeKeys(drawing);
    const corner = ({ parentId }: { parentId?: string }) =>
      (parentId && getInternalNode(parentId)?.internals.positionAbsolute) || { x: 0, y: 0 };
    // One that was moved a moment ago is not drawn there yet.
    const own = placed.current[keyOf(other.id)] ?? other.position;
    const [x, y] = [own.x + corner(other).x, own.y + corner(other).y];
    const size = ({ width, height }: { width?: number; height?: number }) => ({ width: width ?? WIDTH, height: height ?? 0 });
    const [mine, its] = [size(node), size(other)];
    const places = {
      "left of": { x: x - mine.width - GAP, y },
      "right of": { x: x + its.width + GAP, y },
      above: { x, y: y - mine.height - GAP },
      below: { x, y: y + its.height + GAP },
    };
    const { x: left, y: top } = corner(node);
    onPlace(node.id, { x: places[side].x - left, y: places[side].y - top });
  });
  return null;
}

/** Bring a component or a composite into view that was selected elsewhere. */
function FollowSelection({ network }: { network: Network }) {
  const selection = useStore((s) => s.session!.selection);
  const isComposite = useStore((s) => onlyGroup(s.session!)?.group === "composite");
  const { drawing } = network;
  const { getInternalNode, getViewport, setCenter } = useReactFlow<CardNode>();
  const area = useViewportStore((s) => `${s.width} ${s.height}`);
  const isOne = selection.length === 1 || isComposite;
  const only = isOne ? (selection[0] ?? null) : null;

  useEffect(() => {
    if (!only) return;
    const isIt = ({ items }: Element) => items.some((item) => sameRef(item, only));
    const id =
      drawing.spots.find(({ element }) => isIt(element))?.id ??
      drawing.links.find(({ element }) => isIt(element))?.from ??
      [...drawing.at].find(([, own]) => own.some(isIt))?.[0];
    const node = id && getInternalNode(id);
    if (!node) return;
    const { positionAbsolute } = node.internals;
    const { x, y, zoom } = getViewport();
    const [width, height] = area.split(" ").map(Number) as [number, number];
    const center = { x: positionAbsolute.x + WIDTH / 2, y: positionAbsolute.y + 20 };
    const at = { x: center.x * zoom + x, y: center.y * zoom + y };
    if (at.x < 0 || at.y < 0 || at.x > width || at.y > height)
      void setCenter(center.x, center.y, { zoom, duration: 300 });
  }, [only?.type, only?.name]);
  return null;
}
