import { ChevronDown } from "lucide-react";
import type { Statistics } from "../../core/generated";
import { format, formatShort, readable } from "../../ui/scale";

/** So many prices stand among the figures if there are many. The server puts the main ones first. */
const MAIN_PRICES = 5;

interface Folding {
  isOpen: boolean;
  onOpen: (isOpen: boolean) => void;
}

const number = (value: unknown) => (typeof value === "number" ? value : null);

const textOf = ({ unit, price }: Statistics["prices"][number]) =>
  price === null
    ? { value: "unknown", unit: "with whole units" }
    : { value: format(number(price) ?? 0, 2), unit: `per ${unit}` };

/** The costs, prices and demand of a run in a few numbers. With `folding`, a long list of prices opens on a click. */
export function Figures({ data, isWhole, folding }: { data: Statistics; isWhole: boolean; folding?: Folding }) {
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
  // A button for a single price would take the place of that price.
  const isUnknown = prices.length > 1 && prices.every(({ price }) => price === null);
  const isLong = folding !== undefined && !isUnknown && prices.length > MAIN_PRICES + 1;
  const main = isUnknown ? [] : isLong ? prices.slice(0, MAIN_PRICES) : prices;
  const others = prices
    .slice(main.length)
    .sort((a, b) => a.bus_carrier.localeCompare(b.bus_carrier, undefined, { sensitivity: "base" }));
  const figures = (
    <dl>
      <Fact label={`Total cost${isMore ? ", with existing capacity" : ""}`} value={formatShort(cost)} />
      {isUnknown && <Fact label="Mean prices" {...textOf(prices[0]!)} />}
      {main.map((price) => (
        <Fact
          key={price.bus_carrier}
          label={`Mean price${prices.length > 1 ? `, ${price.bus_carrier}` : ""}`}
          {...textOf(price)}
        />
      ))}
      {isLong && (
        <div>
          <dt>Other mean prices</dt>
          <dd>
            <button
              data-agent="show_overview.all_prices"
              className="link more-prices"
              aria-expanded={folding.isOpen}
              onClick={() => folding.onOpen(!folding.isOpen)}
            >
              {folding.isOpen ? "Show fewer" : `Show ${others.length} more`} <ChevronDown className="chevron" />
            </button>
          </dd>
        </div>
      )}
      {isMore && <Fact label="Objective" value={formatShort(number(objective) ?? 0)} />}
      {demands.map(({ unit, used }) => {
        const { factor, unit: name } = readable([used], unit);
        return <Fact key={unit} label="Demand" value={formatShort(used / factor)} unit={name} />;
      })}
    </dl>
  );
  if (!isLong || !folding.isOpen) return figures;
  return (
    <>
      {figures}
      <ul className="other-prices" aria-label="Other mean prices">
        {others.map((price) => {
          const { value, unit } = textOf(price);
          return (
            <li key={price.bus_carrier}>
              <span>{price.bus_carrier}</span>
              <span>
                <strong>{value}</strong> <small>{unit}</small>
              </span>
            </li>
          );
        })}
      </ul>
    </>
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
