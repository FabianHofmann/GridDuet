import type { Statistics } from "../../core/generated";
import { format, formatShort, readable } from "../../ui/scale";

const number = (value: unknown) => (typeof value === "number" ? value : null);

/** The costs, prices and demand of a run in a few numbers. */
export function Figures({ data, isWhole }: { data: Statistics; isWhole: boolean }) {
  const { carriers, prices, objective, total_cost } = data;
  const loads = carriers.filter((row) => row.type === "Load");
  /** One sum for each unit. Loads that only give, such as emissions, are no demand. */
  const demands = [...Map.groupBy(loads, ({ unit }) => unit)]
    .map(([unit, rows]) => ({
      unit,
      used: rows.reduce((sum, row) => sum + (number(row.withdrawn) ?? 0), 0),
    }))
    .filter(({ used }, _, all) => used !== 0 || all.length === 1);
  const cost = number(total_cost) ?? 0;
  // The objective leaves out the capital cost of capacity that exists already.
  const isMore =
    isWhole && Math.abs(cost - (number(objective) ?? 0)) > 1e-3 * Math.abs(cost);
  return (
    <dl>
      <Fact label={`Total cost${isMore ? ", with existing capacity" : ""}`} value={formatShort(cost)} />
      {prices.map(({ bus_carrier, unit, price }) => (
        <Fact
          key={bus_carrier}
          label={`Mean price${prices.length > 1 ? `, ${bus_carrier}` : ""}`}
          value={price === null ? "unknown" : format(number(price) ?? 0, 2)}
          unit={price === null ? "with whole units" : `per ${unit}`}
        />
      ))}
      {isMore && <Fact label="Objective" value={formatShort(number(objective) ?? 0)} />}
      {demands.map(({ unit, used }) => {
        const { factor, unit: name } = readable([used], unit);
        return <Fact key={unit} label="Demand" value={formatShort(used / factor)} unit={name} />;
      })}
    </dl>
  );
}

export const Fact = (props: { label: string; value: string; unit?: string }) => (
  <div>
    <dt>{props.label}</dt>
    <dd>
      {props.value} {props.unit && <small>{props.unit}</small>}
    </dd>
  </div>
);
