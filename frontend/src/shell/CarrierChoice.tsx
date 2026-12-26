import { ListFilter } from "lucide-react";
import { useMemo, useRef } from "react";
import { countCarriers, withCarriers } from "../core/carriers";
import { drawCarriers, reveal, useDrawnCarriers } from "../core/drawn";
import { refKey, useShown } from "../core/preview";
import { useStore } from "../core/store";
import { useTold } from "../core/view";

/** Chooses the energy carriers that the map and the schematic draw. */
export function CarrierChoice({ withResults = false }: { withResults?: boolean }) {
  const { items, kinds } = useShown(!withResults);
  const selection = useStore((s) => s.session!.selection);
  const drawn = useDrawnCarriers(items);
  const list = useRef<HTMLDivElement>(null);
  useTold("carriers", drawn);
  const carriers = useMemo(() => [...countCarriers(items)], [items]);
  const colors = useMemo(
    () =>
      new Map(
        items.filter(({ type }) => type === "Carrier").map((c) => [c.name, String(c.values.color ?? "")]),
      ),
    [items],
  );
  /** Something is selected, but the chosen carriers leave out all of it. */
  const isSelectionHidden = useMemo(() => {
    if (!drawn || selection.length === 0) return false;
    const visible = new Set(withCarriers(items, drawn, kinds).map(refKey));
    return selection.every((ref) => !visible.has(refKey(ref)));
  }, [items, drawn, kinds, selection]);

  if (carriers.length < 2) return null;
  const names = carriers.map(([name]) => name);
  const shown = drawn ?? names;
  const nameOf = (carrier: string) => carrier || "none";
  const label = !drawn
    ? "All energy carriers"
    : drawn.length === 1
      ? nameOf(drawn[0]!)
      : `${drawn.length} of ${names.length} carriers`;
  return (
    <>
      {isSelectionHidden && (
        <button
          data-agent="look_at.components"
          title="Draw the energy carriers of the selection, too"
          onClick={() => reveal(selection)}
        >
          Show the selection
        </button>
      )}
      <button
        data-agent="step"
        popoverTarget="drawn-carriers"
        aria-label={`Energy carriers to draw: ${label}`}
        title="Choose which energy carriers to draw"
        className={drawn ? "active" : ""}
        onClick={(e) => {
          const { right, bottom } = e.currentTarget.getBoundingClientRect();
          const { style } = list.current!;
          style.top = `${bottom + 6}px`;
          style.right = `${window.innerWidth - right}px`;
          style.maxHeight = `${Math.max(160, window.innerHeight - bottom - 20)}px`;
        }}
      >
        <ListFilter /> <span>{label}</span>
      </button>
      <div id="drawn-carriers" ref={list} popover="auto" className="drawn-carriers" role="group" aria-label="Energy carriers to draw">
        <button data-agent="look_at.carriers" aria-disabled={!drawn} onClick={() => drawCarriers(null)}>
          Draw all
        </button>
        <ul>
          {carriers.map(([name, count]) => {
            const isShown = shown.includes(name);
            return (
              <li key={name}>
                <label>
                  <input
                    data-agent="look_at.carriers"
                    type="checkbox"
                    checked={isShown}
                    // An empty drawing would help no one.
                    disabled={isShown && shown.length === 1}
                    onChange={() =>
                      drawCarriers(isShown ? shown.filter((n) => n !== name) : [...shown, name])
                    }
                  />
                  <i className="dot" style={{ background: colors.get(name) || "var(--muted)" }} />
                  <span>{nameOf(name)}</span> <small>{count.toLocaleString()}</small>
                </label>
                <button
                  data-agent="look_at.carriers"
                  className="quiet"
                  aria-label={`Only ${nameOf(name)}`}
                  onClick={() => drawCarriers([name])}
                >
                  Only
                </button>
              </li>
            );
          })}
        </ul>
        <small>A link is drawn if the carriers at both of its ends are.</small>
      </div>
    </>
  );
}
