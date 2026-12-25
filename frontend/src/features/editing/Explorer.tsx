import { Plus, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { startDraft } from "../../core/draft";
import { select, useStore } from "../../core/store";
import { CATALOGUE, TYPES } from "../../core/catalogue";
import type { ComponentType, Item, Ref } from "../../core/generated";
import { TypeDot } from "../../ui/TypeDot";
import "./editing.css";

/** Longer lists start closed, and show this many entries at a time. */
const PAGE = 50;

export function Explorer() {
  const items = useStore((s) => s.items);
  const network = useStore((s) => s.session!.network);
  const selection = useStore((s) => s.session!.selection);
  const [query, setQuery] = useState("");
  const others = Object.entries(network.other_components);
  const byType = useMemo(() => {
    const wanted = query.toLowerCase();
    const found = items.filter((item) => item.name.toLowerCase().includes(wanted));
    return Map.groupBy(found, (item) => item.type);
  }, [items, query]);

  return (
    <nav aria-label="Components">
      <div className="search">
        <Search />
        <input
          data-agent="get_components select"
          type="search"
          placeholder="Find a component"
          aria-label="Find a component"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      {TYPES.filter((type) => network.counts[type] > 0 || !CATALOGUE[type].outdated).map((type) => (
        <TypeList
          key={`${network.id} ${type}`}
          type={type}
          items={byType.get(type) ?? []}
          count={network.counts[type]}
          selection={selection.filter((ref) => ref.type === type)}
          searching={query !== ""}
        />
      ))}
      {others.length > 0 && (
        <p className="muted">
          Not shown: {others.map(([type, count]) => `${count} ${type}`).join(", ")}. They are
          kept and still count in the optimization.
        </p>
      )}
    </nav>
  );
}

function TypeList(props: {
  type: ComponentType;
  items: Item[];
  count: number;
  selection: Ref[];
  searching: boolean;
}) {
  const { type, items, count, searching } = props;
  const draft = useStore((s) => s.draft?.type);
  const [limit, setLimit] = useState(PAGE);
  const chosen = new Set(props.selection.map((ref) => ref.name));
  const [isOpen, setOpen] = useState(false);
  const current = useRef<HTMLButtonElement>(null);
  // The selected ones are always in the list, also beyond its end.
  const shown = items.filter((item, index) => index < limit || chosen.has(item.name));
  const only = chosen.size === 1 ? [...chosen][0] : null;

  // Short lists start open, and a selection opens any. Only the user closes them.
  const isShort = count > 0 && count <= PAGE;
  useEffect(() => {
    if (isShort || chosen.size > 0) setOpen(true);
  }, [isShort, chosen.size > 0]);
  useEffect(() => {
    if (only) current.current?.scrollIntoView({ block: "nearest" });
  }, [only]);

  return (
    <details
      data-agent="page"
      open={searching ? items.length > 0 : isOpen}
      onToggle={(e) => {
        if (!searching) setOpen(e.currentTarget.open);
      }}
    >
      <summary data-empty={count === 0}>
        <TypeDot type={type} /> {type} <small>{count}</small>
        {!CATALOGUE[type].outdated && (
          <button
            data-agent="create_components"
            className="quiet icon"
            title={`Add ${type}`}
            aria-label={`Add ${type}`}
            aria-pressed={draft === type}
            onClick={(e) => {
              e.preventDefault();
              startDraft(type);
            }}
          >
            <Plus />
          </button>
        )}
      </summary>
      {shown.map((item) => (
        <button
          data-agent="select"
          key={item.name}
          ref={item.name === only ? current : undefined}
          className="item"
          aria-pressed={chosen.has(item.name)}
          onClick={(e) => select([item], e.ctrlKey || e.metaKey)}
        >
          {item.name}
        </button>
      ))}
      {shown.length < items.length && (
        <button data-agent="page" className="item more" onClick={() => setLimit(limit + 4 * PAGE)}>
          Show more of {items.length}
        </button>
      )}
    </details>
  );
}
