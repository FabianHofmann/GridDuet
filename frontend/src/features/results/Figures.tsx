import { ChevronDown } from "lucide-react";
import type { Statistics } from "../../core/generated";
import type { ReactNode } from "react";
import { format, formatShort, readable } from "../../ui/scale";
import { Currency, useCurrency } from "./Currency";
import { changeOf, clock, lengthOf, SAME } from "./previous";

/** So many prices stand among the figures if there are many. The server puts the main ones first. */
const MAIN_PRICES = 5;

interface Folding {
  isOpen: boolean;
  onOpen: (isOpen: boolean) => void;
}

const number = (value: unknown) => (typeof value === "number" ? value : null);

const textOf = ({ unit, price }: Statistics["prices"][number], currency: string | null) =>
  price === null
    ? { value: "unknown", unit: "with whole units" }
    : { value: format(number(price) ?? 0, 2), unit: `${currency ? `${currency} ` : ""}per ${unit}` };

/** The costs, prices and demand of a run in a few numbers. With `folding`, a long list of prices opens on a click, and the numbers say how they have changed since the run before. */
export function Figures({ data, isWhole, folding }: { data: Statistics; isWhole: boolean; folding?: Folding }) {
  const { prices, objective, total_cost, demand } = data;
  const currency = useCurrency();
  // A report is about its own time, and has no buttons.
  const previous = folding ? data.previous : null;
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
  const length = lengthOf(data.hours);
  /** What a number was in the run before. */
  const since = (now: unknown, before: unknown, inWords: (value: number) => string) => {
    const text = changeOf(now, before);
    return text && text !== SAME ? { text, title: `${inWords(before as number)} in the run before${clock(previous!.solved_at)}` } : undefined;
  };
  const priceBefore = (price: Statistics["prices"][number]) =>
    previous &&
    since(
      price.price,
      previous.prices.find(({ bus_carrier, unit }) => bus_carrier === price.bus_carrier && unit === price.unit)?.price,
      (value) => format(value, 2),
    );
  const figures = (
    <dl>
      <Fact
        label={`Total cost${isMore ? ", with existing capacity" : ""}`}
        value={formatShort(cost)}
        unit={<Currency isEditable={folding !== undefined} />}
        change={previous && since(total_cost, previous.total_cost, formatShort)}
      />
      {isUnknown && <Fact label="Mean prices" {...textOf(prices[0]!, currency)} />}
      {main.map((price) => (
        <Fact
          key={price.bus_carrier}
          label={`Mean price${prices.length > 1 ? `, ${price.bus_carrier}` : ""}`}
          {...textOf(price, currency)}
          change={priceBefore(price)}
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
      {isMore && <Fact label="Objective" value={formatShort(number(objective) ?? 0)} unit={currency} change={previous && since(objective, previous.objective, formatShort)} />}
      {demand.map(({ unit, amount }) => {
        const used = number(amount) ?? 0;
        const { factor, unit: name } = readable([used], unit);
        const before = previous?.demand.find((one) => one.unit === unit)?.amount;
        return (
          <Fact
            key={unit}
            label={length ? `Demand in ${length}` : "Demand"}
            value={formatShort(used / factor)}
            unit={name}
            change={previous && since(used, before, (value) => `${formatShort(value / factor)} ${name}`)}
          />
        );
      })}
    </dl>
  );
  if (!isLong || !folding.isOpen) return figures;
  return (
    <>
      {figures}
      <ul className="other-prices" aria-label="Other mean prices">
        {others.map((price) => {
          const { value, unit } = textOf(price, currency);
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

export const Fact = (props: {
  label: string;
  value: string;
  unit?: ReactNode;
  /** Since the run before. */
  change?: { text: string; title: string } | null;
}) => (
  <div>
    <dt>{props.label}</dt>
    <dd>
      {props.value} {props.unit && <small>{props.unit}</small>}
      {props.change && (
        <small className="change" title={props.change.title}>
          {props.change.text}
        </small>
      )}
    </dd>
  </div>
);
