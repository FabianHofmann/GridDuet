import { useReactFlow, useViewportStore, type FitViewOptions } from "@xyflow/react";
import { useEffect, useRef, type RefObject } from "react";
import type { Element } from "../../core/catalogue";
import { busesOf } from "../../core/look";
import { useRequest } from "../../core/opened";
import { busesAround } from "../../core/composites";
import { onlyGroup } from "../../core/groups";
import { compositeId, type Sketch } from "../../core/sketch";
import { sameRef, useStore } from "../../core/store";
import { WIDTH, type Arranged, type Positions } from "./layout";
import { type CardNode, type Network, placeKeys } from "./network";

/** Between two buses that the agent puts side by side. */
const GAP = 70;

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
export function useSteadyView(drawing: Sketch, arranged: Arranged, nodes: CardNode[], moved: RefObject<boolean>, fit: FitViewOptions) {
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

/** Show the whole network in a panel of another size, unless the user has moved it. */
export function KeepFitted({ moved, fit }: { moved: RefObject<boolean>; fit: FitViewOptions }) {
  const area = useViewportStore((s) => `${s.width} ${s.height}`);
  const { fitView } = useReactFlow();
  useEffect(() => {
    if (!moved.current) void fitView(fit);
  }, [area, fit]);
  return null;
}

/** Do what the agent asks for: show components, or move a bus. */
export function FollowAgent(props: {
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
export function FollowSelection({ network }: { network: Network }) {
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
