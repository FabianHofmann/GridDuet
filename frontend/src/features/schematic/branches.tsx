import { BezierEdge, MarkerType, type EdgeProps } from "@xyflow/react";
import { useMemo } from "react";
import { CATALOGUE, parallel } from "../../core/catalogue";
import type { useDrawnChanges } from "../../core/changes";
import { branchColor, css, palette } from "../../core/colors";
import type { Ref } from "../../core/generated";
import type { useFlows } from "../../core/moment";
import { refKey } from "../../core/preview";
import { useReused } from "../../core/reuse";
import { useTheme } from "../../core/theme";
import { compositeId, kindOf } from "../../core/sketch";
import { signed, together } from "../../ui/exchange";
import type { Positions } from "./layout";
import { PORTS, idOf, type BranchEdge, type Network } from "./network";

type Flows = ReturnType<typeof useFlows>;

/** A length for a branch that is the same at each zoom. */
const onScreen = (pixels: number) => `calc(${pixels}px / var(--scale))`;

/**
 * A branch between the middles of two cards, moved to its own place there. The library could
 * do that with more handles, but those would be most of what a large drawing consists of.
 */
function BranchPath({ data, sourceX, targetX, ...rest }: EdgeProps<BranchEdge>) {
  const shift = data?.shift ?? 0;
  return <BezierEdge {...rest} sourceX={sourceX + shift} targetX={targetX + shift} />;
}

export const edgeTypes = { branch: BranchPath };

/** Every branch of the drawing, with its colour, its direction and what it says. */
export function useBranches(props: {
  network: Network;
  positions: Positions;
  flows: Flows["flows"];
  exchanges: Flows["exchanges"];
  moment: Flows["moment"];
  /** What the colours say while the drawing compares two cases. */
  changed: ReturnType<typeof useDrawnChanges>;
  selection: Ref[];
  withResults: boolean;
  far: boolean;
}): BranchEdge[] {
  const { network, positions, flows, exchanges, moment, changed, selection, withResults, far } = props;
  const { drawing } = network;
  const { isDark } = useTheme();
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
      const color = css(kind ? palette().kinds[kind] : changed ? (change?.color ?? palette().uncompared) : branchColor(type, flow?.loading));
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
  }, [network, positions, flows, exchanges, changed, moment, selection, withResults, far, isDark]);
  return useReused(drawnEdges, idOf);
}
