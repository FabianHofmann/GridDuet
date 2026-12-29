import { Position, ViewportPortal, getBezierPath } from "@xyflow/react";
import { memo, useMemo, type CSSProperties, type MouseEvent, type PointerEvent, type RefObject } from "react";
import { CLICKS } from "./clicks";
import { WIDTH } from "./layout";
import { HANDLE, type BranchEdge, type CardNode } from "./network";

/** With more branches than this, nobody goes through them with the keys, and each stop takes time. */
const FEW = 200;

/**
 * All branches in one picture, for a view from far away, which can have thousands. The library
 * makes a picture and a component of its own for each one, which takes seconds.
 */
export function FarBranches({ edges, nodes, pressed }: {
  edges: BranchEdge[];
  nodes: CardNode[];
  /** Where Shift was held and the button went down. */
  pressed: RefObject<BranchEdge | null>;
}) {
  const byId = useMemo(() => new Map(edges.map((edge) => [edge.id, edge])), [edges]);
  const paths = useMemo(() => {
    const known = new Map(nodes.map((node) => [node.id, node]));
    /** The middle of the upper side of a card. The library keeps it inside its frame, too. */
    const middle = (id: string) => {
      const card = known.get(id);
      if (!card) return null;
      const frame = card.parentId === undefined ? undefined : known.get(card.parentId);
      const height = card.height ?? 0;
      let { x, y } = card.position;
      if (frame) {
        x = frame.position.x + Math.min(Math.max(x, 0), (frame.width ?? 0) - WIDTH);
        y = frame.position.y + Math.min(Math.max(y, 0), (frame.height ?? 0) - height);
      }
      return { x: x + WIDTH / 2, y, height };
    };
    return edges.map(({ source, target, data }) => {
      const [from, to] = [middle(source), middle(target)];
      if (!from || !to) return null;
      const shift = data?.shift ?? 0;
      return getBezierPath({
        sourceX: from.x + shift,
        sourceY: from.y + from.height + HANDLE / 2,
        sourcePosition: Position.Bottom,
        targetX: to.x + shift,
        targetY: to.y - HANDLE / 2,
        targetPosition: Position.Top,
      })[0];
    });
  }, [edges, nodes]);

  const edgeAt = (e: MouseEvent) => byId.get((e.target as Element).closest<SVGElement>("[data-id]")?.dataset.id ?? "");
  const on = (does: (e: MouseEvent, edge: BranchEdge) => void) => (e: MouseEvent) => {
    const edge = edgeAt(e);
    if (edge) does(e, edge);
  };
  /** Shift draws a box, also from here. For React, the pane is not around this picture. */
  const startBox = (e: PointerEvent<SVGElement>) => {
    if (!e.shiftKey) return;
    e.currentTarget.closest(".react-flow__pane")?.dispatchEvent(new window.PointerEvent("pointerdown", e.nativeEvent));
    // Without a box, the pane gets the click.
    pressed.current = edgeAt(e) ?? null;
  };
  return (
    <ViewportPortal>
      <svg
        className="far-branches"
        data-agent="select look_at.open_composites"
        onPointerDown={startBox}
        onClick={on(CLICKS.onEdgeClick)}
        onDoubleClick={on(CLICKS.onEdgeDoubleClick)}
        onContextMenu={on(CLICKS.onEdgeContextMenu)}
      >
        {edges.map(({ id, ariaLabel, className, style }, index) =>
          paths[index] && <FarBranch key={id} id={id} label={ariaLabel} className={className} style={style} path={paths[index]} canFocus={edges.length <= FEW} />,
        )}
      </svg>
    </ViewportPortal>
  );
}

interface FarBranchProps {
  id: string;
  label?: string;
  className?: string;
  style?: CSSProperties;
  path: string;
  canFocus: boolean;
}

/** With the names that the library uses, for the same looks. */
const FarBranch = memo(({ id, label, className, style, path, canFocus }: FarBranchProps) => (
  <g data-id={id} className={`react-flow__edge selectable nopan ${className}`} role="group" aria-label={label} tabIndex={canFocus ? 0 : undefined}>
    <path className="react-flow__edge-path" d={path} style={style} />
    <path className="react-flow__edge-interaction" d={path} />
  </g>
));
