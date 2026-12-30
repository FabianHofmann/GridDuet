import { visible } from "../../core/colors";
import { CATALOGUE, isBusAttribute, refKey } from "../../core/catalogue";
import { carrierOf } from "../../core/carriers";
import type { ComponentType, InputSummary, Item, Shown } from "../../core/generated";
import { act, select, useStore } from "../../core/store";
import { TypeDot } from "../../ui/TypeDot";
import { format, formatShort, readable } from "../../ui/scale";
import { Fact } from "./Figures";
import { Scope } from "./Scope";
import { SourceContext } from "./source";
import { useChosen } from "../../core/useChosen";
import { useResult } from "./useResult";
import "./results.css";

type Row = InputSummary["technologies"][number];

/** The inputs of what is selected, or of the whole network, like the overview of the results. */
export function InputOverview() {
  return (
    <SourceContext value="inputs">
      <Summary />
    </SourceContext>
  );
}

function Summary() {
  const chosen = useChosen();
  const found = useResult("get_statistics", { components: chosen.refs, source: "inputs" });
  const data = found.data as InputSummary | null;
  if (!data) return null;
  return (
    <section className="panel overview" aria-label="Overview of the inputs">
      <div className="totals">
        <Scope chosen={chosen} />
        <KeyNumbers data={data} />
      </div>
      <Types counts={data.counts} />
      {data.technologies.length > 0 && <Technologies rows={data.technologies} refs={chosen.refs} />}
    </section>
  );
}

const number = (value: unknown) => (typeof value === "number" ? value : null);

function Amount({ label, amount, unit }: { label: string; amount: unknown; unit: string }) {
  const value = number(amount) ?? 0;
  const scale = readable([value], unit);
  return <Fact label={label} value={formatShort(value / scale.factor)} unit={scale.unit} />;
}

function KeyNumbers({ data }: { data: InputSummary }) {
  const { counts, generation, storage, demand, snapshots } = data;
  const hours = number(data.hours) ?? 0;
  return (
    <dl>
      <Fact label="Components" value={format(counts.reduce((sum, { count }) => sum + count, 0))} />
      {generation.map(({ unit, amount }) => (
        <Amount key={unit} label="Generators" amount={amount} unit={unit} />
      ))}
      {storage.map(({ unit, amount }) => (
        <Amount key={unit} label="Storage" amount={amount} unit={unit} />
      ))}
      {demand.map(({ unit, amount }) => (
        <Amount key={unit} label="Demand" amount={amount} unit={unit} />
      ))}
      {demand.map(({ peak, peak_unit }) => (
        <Amount key={peak_unit} label="Peak demand" amount={peak} unit={peak_unit} />
      ))}
      <Fact
        label="Snapshots"
        value={format(snapshots)}
        unit={hours === snapshots ? undefined : `for ${formatShort(hours)} hours`}
      />
    </dl>
  );
}

const pluralOf = (type: ComponentType) => CATALOGUE[type].plural.replaceAll("_", " ");

/** How many there are of each type. A click leads to them. */
function Types({ counts }: { counts: InputSummary["counts"] }) {
  return (
    <div className="type-counts" role="group" aria-label="Number of components">
      {counts.map(({ type, count }) => (
        <button
          data-agent="show_table.type"
          key={type}
          className="link"
          title={`Show all ${pluralOf(type)} in the tab Components`}
          onClick={() => act("show_table", { type })}
        >
          <TypeDot type={type} /> {format(count)} {count === 1 ? type.toLowerCase() : pluralOf(type)}
        </button>
      ))}
    </div>
  );
}

/**
 * Whether a component is in a selection. A bus stands for everything at it, and a carrier for
 * all that has it and for its buses, as in `covered` of the server.
 */
function membersOf(refs: Shown[] | null, items: Item[]) {
  if (!refs) return () => true;
  const keys = new Set(refs.map(refKey));
  const carriers = new Set(refs.flatMap(({ type, name }) => (type === "Carrier" ? name : [])));
  if (carriers.size > 0)
    for (const item of items) if (item.type === "Bus" && carriers.has(carrierOf(item))) keys.add(refKey(item));
  return (item: Item) =>
    keys.has(refKey(item)) ||
    carriers.has(String(item.values.carrier ?? "")) ||
    (item.composite && keys.has(refKey({ type: "Composite", name: item.composite }))) ||
    Object.entries(item.values).some(
      ([key, bus]) => isBusAttribute(key) && keys.has(refKey({ type: "Bus", name: String(bus) })),
    );
}

const COLUMNS: { title: string; hint?: string; value: (row: Row) => unknown; text: (value: number, row: Row) => string }[] = [
  { title: "Number", hint: "Also those that are not active, which have no capacity here", value: (row) => row.count, text: (v) => format(v) },
  { title: "Installed", value: (row) => row.capacity, text: (v, row) => `${formatShort(v)} ${row.capacity_unit}` },
  {
    title: "Can expand to",
    value: (row) => row.expansion_limit,
    text: (v, row) => `${formatShort(v)} ${row.capacity_unit}`,
  },
  { title: "Available", value: (row) => row.availability, text: (v) => `${format(v * 100)} %` },
  { title: "Marginal cost", value: (row) => row.marginal_cost, text: (v, row) => `${format(v, 2)} per ${row.unit}` },
  {
    title: "Investment cost",
    value: (row) => row.investment_cost,
    text: (v, row) => `${formatShort(v)} per ${row.capacity_unit}`,
  },
];

function Technologies({ rows, refs }: { rows: Row[]; refs: Shown[] | null }) {
  const shown = COLUMNS.filter(({ value }) => rows.some((row) => value(row)));
  const choose = ({ type, carrier }: Row) => {
    const { items } = useStore.getState();
    const isIn = membersOf(refs, items);
    void select(items.filter((item) => item.type === type && (item.values.carrier ?? "") === carrier && isIn(item)));
  };
  return (
    <table className="carriers" aria-label="Technologies">
      <thead>
        <tr>
          <th>Technology</th>
          {shown.map(({ title, hint }) => (
            <th key={title} className="number" title={hint}>
              {title}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={`${row.type}/${row.carrier}`}>
            <td>
              <button
                data-agent="select"
                className="link"
                title={`Select these components of the type ${row.type}`}
                onClick={() => choose(row)}
              >
                <i className="dot" style={{ background: visible(row.color) }} /> {row.label} <small>{row.type}</small>
              </button>
            </td>
            {shown.map(({ title, value, text }) => {
              const found = value(row);
              const amount = number(found);
              return (
                <td key={title} className="number">
                  {found === "inf" ? "no limit" : amount === null ? "" : text(amount, row)}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
