import { Check, Circle } from "lucide-react";
import { askAgent } from "../../core/ask";
import { NEW_COMPONENT, startDraft } from "../../core/draft";
import type { ComponentType } from "../../core/generated";
import { goTo, openPanel } from "../../core/opened";
import { useStore } from "../../core/store";
import { FILES } from "./FileButtons";

/** What a network needs before it can be optimized. */
const STEPS: { type: ComponentType; todo: string; why: string }[] = [
  { type: "Bus", todo: "Add a bus", why: "a place in the network. Click on the map to put it there" },
  { type: "Load", todo: "Add a load", why: "what is used at a bus" },
  { type: "Generator", todo: "Add a generator", why: "what supplies it, with a capacity and a cost" },
];
/** Larger networks may supply their demand in other ways. */
const SMALL = 12;

/** What to do first in a network that is empty, or almost. */
export function FirstSteps() {
  const counts = useStore((s) => s.session!.network.counts);
  const isStarted = useStore((s) => s.session!.results !== null);
  const total = Object.values(counts).reduce((sum, count) => sum + count, 0);
  const next = STEPS.find(({ type }) => !counts[type]);
  if (!next || isStarted || total > SMALL) return null;
  return (
    <section className="first-steps" aria-label="First steps">
      <h2>{counts.Bus ? "Next steps" : "This network is empty"}</h2>
      <ol>
        {STEPS.map(({ type, todo, why }) => (
          <li key={type} data-done={counts[type] > 0}>
            {counts[type] > 0 ? <Check aria-label="Done" /> : <Circle aria-hidden />}
            <button
              data-agent="create_components open_panel.panel"
              className={type === next.type ? "primary" : undefined}
              disabled={type !== "Bus" && !counts.Bus}
              onClick={() => {
                // A click on the schematic gives a bus no place.
                if (type === "Bus") openPanel("map");
                const buses = useStore.getState().items.filter((item) => item.type === "Bus");
                // If there is only one, it is meant.
                startDraft(type, type !== "Bus" && buses.length === 1 ? [buses[0]!.name] : undefined);
                goTo(NEW_COMPONENT);
              }}
            >
              {todo}
            </button>
            <span className="muted">{why}</span>
          </li>
        ))}
      </ol>
      <p>
        Then press <strong>Optimize</strong>. Or{" "}
        <button data-agent="step" className="link" onClick={() => openPanel(FILES.new)}>
          start with an example or a published network
        </button>
        ,{" "}
        <button data-agent="step" className="link" onClick={() => openPanel(FILES.open)}>
          open a file
        </button>{" "}
        or{" "}
        <button
          data-agent="conversation"
          className="link"
          onClick={() => askAgent("Build a small network with me. Ask me first what it should have.")}
        >
          build one with the agent
        </button>
        .
      </p>
    </section>
  );
}
