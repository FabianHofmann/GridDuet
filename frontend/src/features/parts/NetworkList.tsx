import { Archive, Copy, Pencil, X } from "lucide-react";
import { useState } from "react";
import { pickCase } from "../../core/cases";
import { useCommands } from "../../core/commands";
import type { OpenNetwork, ShownCases } from "../../core/generated";
import { act, useStore } from "../../core/store";
import { Menu } from "../../ui/Menu";

const STATUS: Record<OpenNetwork["status"], { text: string; title: string }> = {
  queued: { text: "waiting", title: "Its optimization starts when that of another network has ended" },
  running: { text: "running", title: "An optimization is running" },
  solved: { text: "solved", title: "It has results" },
  outdated: { text: "outdated", title: "It changed since its results were calculated" },
  unsolved: { text: "", title: "It has no results yet" },
};
const HINT = "Click to show it, or with Ctrl to compare it with the others in the statistics";

const duplicate = () => void act("duplicate_network");
const keep = () => void act("duplicate_network", { last_run: true });

/** What makes another network of the shown one. */
export function NetworkMenu() {
  const hasResults = useStore((s) => s.session!.results !== null);
  const networks = useStore((s) => s.session!.networks);
  const shown = useStore((s) => s.session!.network.id);
  const others = networks.filter(({ id }) => id !== shown);
  // data-agent: duplicate_network show_cases close_network
  useCommands([
    { title: "Duplicate the network", section: "Network", words: "copy compare variant", run: duplicate },
    ...(hasResults
      ? [{ title: "Keep these results", section: "Network" as const, words: "compare run copy", run: keep }]
      : []),
    ...others.map(({ id, name }) => ({
      title: `Show the network ${name}`,
      section: "Network" as const,
      words: "switch open",
      run: () => void act("show_cases", { networks: [id] }),
    })),
    ...(others.length > 0
      ? [
          {
            title: "Close the network",
            section: "Network" as const,
            run: () => void act("close_network", { network: shown }),
          },
        ]
      : []),
  ]);
  return (
    <Menu label="Add a network to compare">
      <button data-agent="duplicate_network" title="Then change the copy and compare both" onClick={duplicate}>
        <Copy /> Duplicate this network
      </button>
      <button
        data-agent="duplicate_network.last_run"
        disabled={!hasResults}
        title={hasResults ? "Then change the network, optimize again and compare" : "There are no results yet"}
        onClick={keep}
      >
        <Archive /> Keep these results
      </button>
    </Menu>
  );
}

/** The open networks: one that all views show, and what to compare with it. */
export function NetworkList({ cases }: { cases: ShownCases }) {
  const networks = useStore((s) => s.session!.networks);
  const shown = useStore((s) => s.session!.network.id);
  const [renamed, setRenamed] = useState<number | null>(null);
  const chosen = cases.networks.length > 0 ? cases.networks : [shown];
  const isAll = chosen.length === networks.length;

  const choose = (next: number[]) => {
    // Something is always chosen.
    if (next.length === 0 || (next.length === chosen.length && next.every((id, i) => id === chosen[i]))) return;
    const { difference } = cases;
    void act("show_cases", {
      networks: next,
      difference: difference === "network" && next.length < 2 ? null : difference,
    });
  };

  return (
    <div className="case-choice" role="group" aria-label="Network">
      {networks.length > 1 && (
        <div className="case-title">
          <h4>Network</h4>
          <button
            data-agent="show_cases.networks"
            className="link"
            onClick={() =>
              choose(isAll ? chosen.slice(0, 1) : [...chosen, ...networks.map(({ id }) => id).filter((id) => !chosen.includes(id))])
            }
          >
            {isAll ? "Show one" : "Compare all"}
          </button>
        </div>
      )}
      <ul className="networks">
        {networks.map(({ id, name, path, status, unsaved_changes, has_proposal }) => {
          const isReference = chosen.length > 1 && id === cases.reference;
          if (id === renamed) return <NameField key={id} id={id} name={name} close={() => setRenamed(null)} />;
          return (
            <li key={id} data-shown={id === shown}>
              <button
                data-agent="show_cases.networks"
                className="network"
                aria-pressed={chosen.includes(id)}
                data-first={isReference}
                title={[
                  name,
                  path ?? "No file yet",
                  STATUS[status].title,
                  unsaved_changes && "Unsaved changes",
                  isReference ? "The others are compared with this one" : networks.length > 1 && HINT,
                ]
                  .filter(Boolean)
                  .join("\n")}
                onClick={(e) => choose(pickCase(chosen, id, e.ctrlKey || e.metaKey))}
              >
                <i aria-hidden />
                <span>{name}</span>
                <small className={status === "outdated" ? "warning" : "muted"}>
                  {has_proposal && id !== shown ? "proposal" : STATUS[status].text}
                </small>
              </button>
              <button
                data-agent="rename_network"
                className="quiet icon"
                aria-label={`Rename ${name}`}
                title="Rename"
                onClick={() => setRenamed(id)}
              >
                <Pencil />
              </button>
              {networks.length > 1 && (
                <button
                  data-agent="close_network"
                  className="quiet icon"
                  aria-label={`Close ${name}`}
                  title="Close. Its file stays"
                  onClick={() => void act("close_network", { network: id })}
                >
                  <X />
                </button>
              )}
            </li>
          );
        })}
      </ul>
      {chosen.length > 1 && (
        <label className="reference">
          <span className="muted">Compared with</span>
          <select
            data-agent="show_cases.reference"
            value={cases.reference ?? chosen[0]}
            onChange={(e) => void act("show_cases", { reference: Number(e.target.value), difference: cases.difference })}
          >
            {networks
              .filter(({ id }) => chosen.includes(id))
              .map(({ id, name }) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
          </select>
        </label>
      )}
    </div>
  );
}

function NameField({ id, name, close }: { id: number; name: string; close: () => void }) {
  const [text, setText] = useState(name);
  const save = () => {
    if (text.trim() && text.trim() !== name) void act("rename_network", { network: id, name: text.trim() });
    close();
  };
  return (
    <li>
      <form
        data-agent="rename_network"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <input
          data-agent="rename_network.name"
          aria-label="Name of the network"
          autoFocus
          maxLength={100}
          value={text}
          onFocus={(e) => e.target.select()}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Escape") return;
            e.stopPropagation();
            close();
          }}
          onBlur={save}
        />
      </form>
    </li>
  );
}
