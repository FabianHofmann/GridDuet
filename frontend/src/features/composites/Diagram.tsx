import { useMemo } from "react";
import type { CompositeTypeInfo } from "../../core/generated";
import { TypeDot } from "../../ui/TypeDot";
import { arrange } from "./diagram";

const WIDTH = 136;
const HEIGHT = 30;
const GAP = { x: 54, y: 14 };

/** How the parts of a type are connected, and to which buses of the network. */
export function Diagram({ type }: { type: CompositeTypeInfo }) {
  const { nodes, edges } = useMemo(() => arrange(type.parts), [type.parts]);
  const rows = Math.max(...nodes.map(({ row }) => row)) + 1;
  const columns = Math.max(...nodes.map(({ column }) => column)) + 1;
  const height = rows * (HEIGHT + GAP.y) - GAP.y;
  const place = new Map(
    nodes.map((node) => {
      const others = nodes.filter(({ column }) => column === node.column).length;
      const top = (height - (others * (HEIGHT + GAP.y) - GAP.y)) / 2;
      return [node.id, { x: node.column * (WIDTH + GAP.x), y: top + node.row * (HEIGHT + GAP.y) }];
    }),
  );
  const width = columns * (WIDTH + GAP.x) - GAP.x;
  const arrow = `arrow-${type.name}`;
  return (
    <div className="composite-diagram" role="img" aria-label={`Parts of ${type.name}`}>
      <div style={{ width, height }}>
        <svg width={width} height={height}>
          <marker id={arrow} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0 0L8 4L0 8z" />
          </marker>
          {edges.map(({ from, to, isDirected }, index) => {
            const [a, b] = [place.get(from)!, place.get(to)!];
            const side = b.x > a.x ? 1 : -1;
            const x1 = side > 0 ? a.x + WIDTH : a.x;
            const x2 = side > 0 ? b.x : b.x + WIDTH;
            const [y1, y2] = [a.y + HEIGHT / 2, b.y + HEIGHT / 2];
            const middle = (x1 + x2) / 2;
            return (
              <path
                key={index}
                className="edge"
                d={`M${x1} ${y1}C${middle} ${y1} ${middle} ${y2} ${x2} ${y2}`}
                markerEnd={isDirected ? `url(#${arrow})` : undefined}
              />
            );
          })}
        </svg>
        {nodes.map(({ id, part, label }) => {
          const { x, y } = place.get(id)!;
          return (
            <span
              key={id}
              className={part ? "node" : "node outer"}
              style={{ left: x, top: y, width: WIDTH, height: HEIGHT }}
              title={part ? `${part.type} ${part.name}` : `A bus of the network: ${label}`}
            >
              <TypeDot type={part?.type ?? "Bus"} symbol />
              <span className="name">{label}</span>
            </span>
          );
        })}
      </div>
    </div>
  );
}
