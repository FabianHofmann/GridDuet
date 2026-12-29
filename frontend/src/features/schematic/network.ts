import { Position, type Edge, type Node } from "@xyflow/react";
import type { CSSProperties } from "react";
import { grouped, type Element } from "../../core/catalogue";
import type { Kinds } from "../../core/preview";
import type { Frame, Sketch, Spot } from "../../core/sketch";
import { WIDTH, type Arranged, type Positions } from "./layout";

export type BusNode = Node<{ spot: Spot; assets: Element[]; kinds: Kinds }, "bus">;
export type FrameNode = Node<{ frame: Frame; kinds: Kinds }, "frame">;
export type CardNode = BusNode | FrameNode;
export type BranchEdge = Edge<{ element: Element; shift: number }, "branch">;
export interface Network {
  drawing: Sketch;
  /** What the agent proposes to do with each component. */
  kinds: Kinds;
}

/** Below this zoom, text is too small to read and buses are plain blocks. */
export const FAR = 0.35;
const MOST_ASSETS = 8;
/** The size of a handle, as in `schematic.css`. Half of it stands out of the card, and branches end there. */
export const HANDLE = 11;
/** Where branches meet a bus, from its middle. Parallel branches use one place each. */
export const PORTS = [0, -26, 26, -52, 52, -78, 78];
export const shown = (assets: Element[]) => grouped(assets, MOST_ASSETS);
export const height = (assets: Element[] = []) => 34 + shown(assets).length * 26;

/** Values for the style sheet. */
export const asStyle = (values: CSSProperties & Record<`--${string}`, string | number>): CSSProperties => values;

/** Under which name the canvas remembers where the user has put something. */
export const placeKeys = ({ frames }: Sketch) => {
  const frameOf = new Map(frames.flatMap(({ id, inside }) => inside.map((bus) => [bus, id])));
  return (id: string) => (frameOf.has(id) ? `${frameOf.get(id)}\n${id}` : id);
};

export function toNodes({ drawing, kinds }: Network, { positions, sizes }: Arranged, placed: Positions = {}): CardNode[] {
  // A frame comes before the cards inside, whose positions count from its corner.
  const frames = drawing.frames.filter(({ id }) => sizes[id] && positions[id]);
  const frameOf = new Map(frames.flatMap(({ id, inside }) => inside.map((bus) => [bus, id])));
  const keyOf = placeKeys(drawing);
  const frameNodes = frames.map((frame): FrameNode => {
    const size = sizes[frame.id]!;
    return {
      id: frame.id,
      type: "frame",
      ariaLabel: `${frame.element.kind ?? "Composite"} ${frame.element.name}`,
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
        ariaLabel: `${spot.element.kind ?? spot.element.type} ${spot.element.name}`,
        ...(frame === undefined ? {} : { parentId: frame, extent: "parent" as const }),
        position: placed[keyOf(id)] ?? { x: x - corner.x, y: y - corner.y },
        data: { spot, assets: own, kinds },
        // With these, buses and branches can be drawn before the page has measured them.
        width: WIDTH,
        height: bottom,
        measured: { width: WIDTH, height: bottom },
        handles: [
          { id: "in", type: "target", position: Position.Top, x: middle - HANDLE / 2, y: -HANDLE / 2, width: HANDLE, height: HANDLE },
          { id: "out", type: "source", position: Position.Bottom, x: middle - HANDLE / 2, y: bottom - HANDLE / 2, width: HANDLE, height: HANDLE },
        ],
      };
    });
  return [...frameNodes, ...cards];
}

export const idOf = ({ id }: { id: string }) => id;

export const elementOf = ({ data }: CardNode): Element => ("spot" in data ? data.spot : data.frame).element;
