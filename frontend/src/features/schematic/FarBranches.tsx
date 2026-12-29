import { Position, ViewportPortal, getBezierPath } from "@xyflow/react";
import { memo, useMemo, type CSSProperties, type MouseEvent } from "react";
import { CLICKS } from "./clicks";
import { WIDTH } from "./layout";
import type { BranchEdge, CardNode } from "./network";

/**
 * All branches in one picture, for a view from far away, which can have thousands. The library
 * makes a picture and a component of its own for each one, which takes seconds.
 */
export function FarBranches({ edges, nodes }: { edges: BranchEdge[]; nodes: CardNode[] }) {
  const byId = useMemo(() => new Map(edges.map((edge) => [edge.id, edge])), [edges]);
  const paths = useMemo(() => {
    const known = new Map(nodes.map((node) => [node.id, node]));
    /** The middle of the upper side of a card. Inside a frame, it counts from the corner. */
    const middle = (id: string) => {
      const card = known.get(id);
      if (!card) return null;
      const frame = card.parentId === undefined ? undefined : known.get(card.parentId);
      const { x, y } = card.position;
      return { x: x + (frame?.position.x ?? 0) + WIDTH / 2, y: y + (frame?.position.y ?? 0), height: card.height ?? 0 };
    };
    return edges.map(({ source, target, data }) => {
      const [from, to] = [middle(source), middle(target)];
      if (!from || !to) return null;
      const shift = data?.shift ?? 0;
      return getBezierPath({
        sourceX: from.x + shift,
        sourceY: from.y + from.height,
        sourcePosition: Position.Bottom,
        targetX: to.x + shift,
        targetY: to.y,
        targetPosition: Position.Top,
      })[0];
    });
  }, [edges, nodes]);

  const on = (does: (e: MouseEvent, edge: BranchEdge) => void) => (e: MouseEvent) => {
    const id = (e.target as Element).closest<SVGElement>("[data-id]")?.dataset.id;
    const edge = id === undefined ? undefined : byId.get(id);
    if (edge) does(e, edge);
  };
  return (
    <ViewportPortal>
      <svg
        className="far-branches"
        data-agent="select look_at.open_composites"
        onClick={on(CLICKS.onEdgeClick)}
        onDoubleClick={on(CLICKS.onEdgeDoubleClick)}
        onContextMenu={on(CLICKS.onEdgeContextMenu)}
      >
        {edges.map(({ id, ariaLabel, className, style }, index) =>
          paths[index] && <FarBranch key={id} id={id} label={ariaLabel} className={className} style={style} path={paths[index]} />,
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
}

/** With the names that the library uses, for the same looks. */
const FarBranch = memo(({ id, label, className, style, path }: FarBranchProps) => (
  <g data-id={id} className={`react-flow__edge selectable nopan ${className}`} role="group" aria-label={label}>
    <path className="react-flow__edge-path" d={path} style={style} />
    <path className="react-flow__edge-interaction" d={path} />
  </g>
));
