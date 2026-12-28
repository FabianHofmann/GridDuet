import { Plus } from "lucide-react";
import { useCommands } from "../../core/commands";
import { NEW_COMPONENT, startDraft, takenNames } from "../../core/draft";
import { editInTable } from "../../core/edit";
import type { Item } from "../../core/generated";
import { goTo } from "../../core/opened";
import { select, useStore } from "../../core/store";

const TYPE = "GlobalConstraint";

/** Start a limit for the emissions. PyPSA fills in the rest for one. */
function addLimit() {
  const name = "CO2 limit";
  const isTaken = takenNames(useStore.getState().items).has(name);
  startDraft(TYPE, [], { sense: "<=", ...(isTaken ? {} : { name }) });
  goTo(NEW_COMPONENT);
}

/** Commands to add a limit, from every view. */
export function LimitCommands() {
  // data-agent: create_components
  useCommands([
    { title: "Add CO2 limit", section: "Add", words: `new create emissions carbon cap budget ${TYPE}`, run: addLimit },
  ]);
  return null;
}

const summary = ({ values: { carrier_attribute, sense, constant } }: Item) =>
  [carrier_attribute, sense, typeof constant === "number" ? constant.toLocaleString() : constant]
    .filter((part) => part !== undefined && part !== "")
    .join(" ");

/** The limits of the whole network that PyPSA knows by itself, such as one for CO2. */
export function Limits() {
  const items = useStore((s) => s.items);
  const limits = items.filter(({ type }) => type === TYPE);
  return (
    <section aria-label="Limits">
      <h3>
        Limits
        <button data-agent="create_components" className="quiet icon" aria-label="New limit" title="New limit, such as for CO2" onClick={addLimit}>
          <Plus />
        </button>
      </h3>
      {limits.map((limit) => (
        <button
          data-agent="show_table select"
          key={limit.name}
          className="entry"
          title={`Edit ${limit.name} in the table`}
          onClick={() => {
            select([{ type: TYPE, name: limit.name }]);
            editInTable(TYPE, limit.name);
          }}
        >
          <span>{limit.name}</span>
          <small>{summary(limit)}</small>
        </button>
      ))}
      {limits.length === 0 && <p className="muted">None yet, such as one for CO2.</p>}
    </section>
  );
}
