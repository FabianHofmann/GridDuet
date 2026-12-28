import { Plus, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import type { GroupInfo, Groups } from "../../core/generated";
import { act } from "../../core/store";
import { Outdated } from "../../ui/Outdated";
import { changesTo, toRows, type Row } from "./rows";

const EMPTY: Row = { old: null, name: "", values: {} };
const USUAL = ["nice_name", "color"];

/** The labels of a group as a table, or a new group. */
export function GroupForm(props: { group: GroupInfo | undefined; groups: Groups; close: () => void }) {
  const { group, groups, close } = props;
  const [before] = useState(() => (group ? toRows(group) : []));
  const isOutdated = group !== undefined && JSON.stringify(toRows(group)) !== JSON.stringify(before);
  const [name, setName] = useState(group?.name ?? "");
  const [rows, setRows] = useState<Row[]>(before.length > 0 ? before : [EMPTY]);
  const [columns, setColumns] = useState(() => [...new Set([...USUAL, ...(group?.columns ?? [])])]);
  const [column, setColumn] = useState("");
  const labels = rows.map((row) => row.name.trim()).filter(Boolean);
  const isTaken = !group && groups.groups.some((other) => other.name === name.trim());
  const isValid =
    !isOutdated &&
    name.trim() !== "" &&
    !isTaken &&
    new Set(labels).size === labels.length &&
    rows.every((row) => row.old === null || row.name.trim() !== "");

  const run = async (done: Promise<boolean>) => {
    if (await done) close();
  };
  const save = (event: FormEvent) => {
    event.preventDefault();
    void run(act("edit_group", changesTo(name.trim(), before, rows)));
  };
  const change = (index: number, next: Partial<Row>) =>
    setRows(rows.map((row, i) => (i === index ? { ...row, ...next } : row)));
  const addColumn = () => {
    if (column.trim() && !columns.includes(column.trim())) setColumns([...columns, column.trim()]);
    setColumn("");
  };

  return (
    <form data-agent="edit_group" onSubmit={save}>
      <h2>{group ? `Group ${group.name}` : "New group"}</h2>
      <p className="muted">
        A group divides the components, for example by country or operator. What is at a bus
        belongs to the label of the bus. To combine energy carriers, such as all kinds of heat,
        add a label for them, select them in the list, and press the folder beside the label.
      </p>
      {!group && (
        <>
          {groups.possible.length > 0 && (
            <div className="choices" role="group" aria-label="From a column">
              <span className="muted">Use a column that is there:</span>
              {groups.possible.map((found) => (
                <button
                  data-agent="edit_group"
                  key={found.name}
                  type="button"
                  title={`Column of ${found.types.join(", ")}`}
                  onClick={() => void run(act("edit_group", { name: found.name }))}
                >
                  {found.name} <small>{found.labels === 1 ? "1 label" : `${found.labels} labels`}</small>
                </button>
              ))}
            </div>
          )}
          <label>
            Name
            <input
              data-agent="edit_group.name"
              required
              autoFocus
              placeholder="country"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          {isTaken && <p className="warning">There is a group with this name.</p>}
        </>
      )}
      {group && group.keys.length > 0 && (
        <p className="muted">Each row stands for one {group.keys.join(" and ")}.</p>
      )}
      {isOutdated && <Outdated />}
      <div className="labels">
        <table>
          <thead>
            <tr>
              <th>Label</th>
              {columns.map((name) => (
                <th key={name}>{name}</th>
              ))}
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                <td>
                  <input
                    data-agent="edit_group.labels edit_group.rename"
                    aria-label={`Label ${index + 1}`}
                    value={row.name}
                    onChange={(e) => change(index, { name: e.target.value })}
                  />
                </td>
                {columns.map((name) => (
                  <td key={name}>
                    <input
                      data-agent="edit_group.labels"
                      aria-label={`${name} of label ${index + 1}`}
                      placeholder={name === "color" ? "#2ca02c" : undefined}
                      value={row.values[name] ?? ""}
                      onChange={(e) =>
                        change(index, { values: { ...row.values, [name]: e.target.value } })
                      }
                    />
                  </td>
                ))}
                <td>
                  <button
                    data-agent="edit_group.remove"
                    type="button"
                    className="quiet icon"
                    aria-label={`Remove label ${index + 1}`}
                    onClick={() => setRows(rows.filter((_, i) => i !== index))}
                  >
                    <X />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="add-line">
        <button
          data-agent="edit_group.labels"
          type="button"
          onClick={() => setRows([...rows, EMPTY])}
        >
          <Plus /> Label
        </button>
        <span className="spacer" />
        <input
          data-agent="edit_group.labels"
          aria-label="Name of a new column"
          placeholder="Another column"
          value={column}
          onChange={(e) => setColumn(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter") return;
            e.preventDefault();
            addColumn();
          }}
        />
        <button
          data-agent="edit_group.labels"
          type="button"
          disabled={!column.trim()}
          onClick={addColumn}
        >
          <Plus /> Column
        </button>
      </div>
      <div className="actions">
        <button className="primary" disabled={!isValid}>
          {group ? "Apply" : "Create"}
        </button>
        <button data-agent="step" type="button" onClick={close}>
          Cancel
        </button>
        <span className="spacer" />
        {group && (
          <button
            data-agent="remove_group"
            type="button"
            onClick={() => void run(act("remove_group", { name: group.name }))}
          >
            Remove the group
          </button>
        )}
      </div>
    </form>
  );
}
