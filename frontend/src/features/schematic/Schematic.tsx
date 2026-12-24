import {
  Background,
  Controls,
  Handle,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import ELK from "elkjs/lib/elk.bundled.js";
import { useEffect, useMemo, useState } from "react";
import { ACCENT, css, loadingColor } from "../../core/colors";
import { isBranch } from "../../core/catalogue";
import type { Item, Ref } from "../../core/generated";
import { loadingByName, sameRef, select, useStore } from "../../core/store";
import { TypeDot } from "../../ui/TypeDot";
import "./schematic.css";

type BusNode = Node<{ bus: Item; assets: Item[]; selection: Ref[] }, "bus">;
type BranchEdge = Edge<{ type: Item["type"] }>;
type Positions = Record<string, { x: number; y: number }>;

const elk = new ELK();
const WIDTH = 190;
const height = (assets: number) => 34 + assets * 26;

function BusCard({ data: { bus, assets, selection } }: NodeProps<BusNode>) {
  const selected = (ref: Ref) => selection.some((other) => sameRef(other, ref));
  return (
    <div className="bus-card" style={{ width: WIDTH }}>
      <Handle type="target" position={Position.Top} />
      <div className="busbar" data-selected={selected(bus)}>
        {bus.name}
      </div>
      {assets.map((asset) => (
        <button
          key={asset.type + asset.name}
          className="asset nodrag"
          data-selected={selected(asset)}
          onClick={(e) => {
            e.stopPropagation();
            select(asset, e.ctrlKey || e.metaKey);
          }}
        >
          <TypeDot type={asset.type} symbol /> {asset.name}
        </button>
      ))}
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}

const nodeTypes = { bus: BusCard };

async function arrange(buses: Item[], lines: Item[], assets: Map<string, Item[]>) {
  const graph = await elk.layout({
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "DOWN",
      "elk.spacing.nodeNode": "50",
      "elk.layered.spacing.nodeNodeBetweenLayers": "70",
    },
    children: buses.map(({ name }) => ({
      id: name,
      width: WIDTH,
      height: height(assets.get(name)?.length ?? 0),
    })),
    edges: lines.map(({ name, values }) => ({
      id: name,
      sources: [String(values.bus0)],
      targets: [String(values.bus1)],
    })),
  });
  return Object.fromEntries(
    (graph.children ?? []).map((n) => [n.id, { x: n.x ?? 0, y: n.y ?? 0 }]),
  );
}

export default function Schematic() {
  const items = useStore((s) => s.items);
  const results = useStore((s) => s.results);
  const selection = useStore((s) => s.session!.selection);
  const [positions, setPositions] = useState<Positions>({});
  const [nodes, setNodes] = useState<BusNode[]>([]);

  const { buses, lines, assets } = useMemo(() => {
    const byBus = new Map<string, Item[]>();
    for (const item of items) {
      const bus = item.values.bus;
      if (typeof bus === "string") byBus.set(bus, [...(byBus.get(bus) ?? []), item]);
    }
    return {
      buses: items.filter((i) => i.type === "Bus"),
      lines: items.filter((i) => isBranch(i.type)),
      assets: byBus,
    };
  }, [items]);

  const topology = JSON.stringify([
    buses.map((b) => [b.name, assets.get(b.name)?.length]),
    lines.map((l) => [l.name, l.values.bus0, l.values.bus1]),
  ]);
  useEffect(() => {
    let current = true;
    void arrange(buses, lines, assets).then((next) => current && setPositions(next));
    return () => {
      current = false;
    };
  }, [topology]);

  useEffect(() => {
    setNodes((old) => {
      const known = new Map(old.map((node) => [node.id, node]));
      return buses
        .filter((bus) => positions[bus.name])
        .map((bus) => ({
          ...known.get(bus.name),
          id: bus.name,
          type: "bus",
          position: positions[bus.name]!,
          data: { bus, assets: assets.get(bus.name) ?? [], selection },
        }));
    });
  }, [buses, assets, positions]);

  useEffect(() => {
    setNodes((old) => old.map((node) => ({ ...node, data: { ...node.data, selection } })));
  }, [selection]);

  const edges = useMemo<BranchEdge[]>(() => {
    const loading = loadingByName(results);
    return lines.map((line) => {
      const selected = selection.some((ref) => sameRef(ref, line));
      return {
        id: line.name,
        source: String(line.values.bus0),
        target: String(line.values.bus1),
        data: { type: line.type },
        ariaLabel: `${line.type} ${line.name}`,
        interactionWidth: 16,
        style: {
          stroke: css(loadingColor(loading.get(line.name))),
          filter: selected ? `drop-shadow(0 0 3px ${css(ACCENT)})` : undefined,
          strokeWidth: selected ? 5 : 3,
        },
      };
    });
  }, [lines, results, selection]);

  return (
    <section className="view" aria-label="Schematic">
      <ReactFlow
        key={Object.keys(positions).length > 0 ? "ready" : "empty"}
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={(changes) => setNodes((old) => changes.applyTo(old))}
        onNodeClick={(e, node) =>
          select({ type: "Bus", name: node.id }, e.ctrlKey || e.metaKey)
        }
        onEdgeClick={(e, edge) =>
          select({ type: edge.data!.type, name: edge.id }, e.ctrlKey || e.metaKey)
        }
        onPaneClick={() => select(null)}
        nodesConnectable={false}
        deleteKeyCode={null}
        multiSelectionKeyCode={null}
        selectionKeyCode={null}
        fitView
        minZoom={0.05}
      >
        <Background />
        <Controls showInteractive={false} />
      </ReactFlow>
    </section>
  );
}
