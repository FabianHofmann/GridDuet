import { useStore } from "../../core/store";
import { useEffect, useRef, useState } from "react";

/** A list shows this many entries at a time. */
const PAGE = 50;

/** The first entries, and those that `isKept` even beyond the end. */
export function usePage<T>(all: T[], isKept: (entry: T) => boolean) {
  const [limit, setLimit] = useState(PAGE);
  const shown = all.filter((entry, index) => index < limit || isKept(entry));
  const more = shown.length < all.length && (
    <button data-agent="page" className="item more" onClick={() => setLimit(limit + 4 * PAGE)}>
      Show more of {all.length.toLocaleString()}
    </button>
  );
  return { shown, more };
}

/** The name of the only item that is selected, to bring it into view. */
export const useOnly = (): string | null =>
  useStore(({ session }) => {
    const { selected_groups: groups, selected_components: components } = session!;
    if (groups.length + components.length !== 1) return null;
    return groups[0]?.label ?? components[0]!.name;
  });

/** Brings an entry into view when it is the only one that is selected. */
export function useReveal(only: string | null) {
  const current = useRef<HTMLButtonElement>(null);
  // Without a list of what it depends on, because the entry may appear later.
  const done = useRef<string | null>(null);
  useEffect(() => {
    if (done.current === only) return;
    if (only !== null && !current.current) return;
    done.current = only;
    current.current?.scrollIntoView({ block: "nearest" });
  });
  return current;
}
