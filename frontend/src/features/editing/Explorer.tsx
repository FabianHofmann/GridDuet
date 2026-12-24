import { Plus, Search } from "lucide-react";
import { useState } from "react";
import { sameRef, select, useStore } from "../../core/store";
import { TYPES } from "../../core/catalogue";
import { TypeDot } from "../../ui/TypeDot";
import "./editing.css";

export function Explorer() {
  const { items, session, draft } = useStore();
  const [query, setQuery] = useState("");
  const { selection, network } = session!;
  const wanted = query.toLowerCase();
  const others = Object.entries(network.other_components);

  return (
    <nav aria-label="Components">
      <div className="search">
        <Search />
        <input
          type="search"
          placeholder="Find a component"
          aria-label="Find a component"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      {TYPES.map((type) => (
        <details key={type} open>
          <summary>
            <TypeDot type={type} /> {type} <small>{network.counts[type]}</small>
            <button
              className="quiet icon"
              title={`Add ${type}`}
              aria-label={`Add ${type}`}
              aria-pressed={draft === type}
              onClick={(e) => {
                e.preventDefault();
                useStore.setState({ draft: type });
              }}
            >
              <Plus />
            </button>
          </summary>
          {items
            .filter((i) => i.type === type && i.name.toLowerCase().includes(wanted))
            .map((item) => (
              <button
                key={item.name}
                className="item"
                aria-pressed={selection.some((ref) => sameRef(ref, item))}
                onClick={(e) => select(item, e.ctrlKey || e.metaKey)}
              >
                {item.name}
              </button>
            ))}
        </details>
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
