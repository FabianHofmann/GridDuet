import { Boxes } from "lucide-react";
import { useMemo } from "react";
import { partsByComposite } from "../core/composites";
import { isOpen, openComposites, useOpenComposites } from "../core/drawn";
import { useShown } from "../core/preview";
import { useTold } from "../core/view";

/** Folds all composites into one element each, or draws all of their parts. */
export function CompositeChoice({ withResults = false }: { withResults?: boolean }) {
  const { items } = useShown(!withResults);
  const open = useOpenComposites();
  useTold("open_composites", open);
  const names = useMemo(() => [...partsByComposite(items).keys()], [items]);
  if (names.length === 0) return null;
  const folded = names.filter((name) => !isOpen(open, name)).length;
  const isFolded = folded === names.length;
  const count = names.length.toLocaleString();
  return (
    <button
      data-agent="look_at.open_composites"
      aria-pressed={isFolded}
      title={isFolded ? "Draw all composites with their parts" : "Draw each composite as one element"}
      onClick={() => openComposites(isFolded ? "all" : [])}
    >
      <Boxes />{" "}
      <span>
        {folded === 0 ? `Fold ${count}` : isFolded ? count : `${folded.toLocaleString()} of ${count}`}{" "}
        {names.length === 1 ? "composite" : "composites"}
        {folded > 0 && " folded"}
      </span>
    </button>
  );
}
