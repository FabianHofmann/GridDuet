import { useState, type FormEvent, type ReactNode } from "react";
import type { Actions, DataRecipe } from "../../core/generated";
import { useStore } from "../../core/store";
import { COST_YEARS } from "./Datasets";
import { readCountries, readKinds, readTechnologies, usualColumn, type Costs, type Demand, type Plants, type Technology } from "./options";

export type Prepare = (given: Actions["prepare_network"]["arguments"]) => Promise<void>;
type PartName = "demand" | "power_plants" | "costs";

interface FormProps {
  recipe: DataRecipe;
  isThere: boolean;
  isBusy: boolean;
  prepare: Prepare;
}

const Field = ({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) => (
  <label>
    <span>
      {label}
      {hint && <small>{hint}</small>}
    </span>
    {children}
  </label>
);

/** The frame of a part: what there is of it now, its options and its buttons. */
function Part(props: FormProps & { part: PartName; title: string; about: string; add: string; children: ReactNode; onRun: () => void }) {
  const { recipe, isThere, isBusy, prepare, part, title, about, add, children, onRun } = props;
  const saved = recipe[part];
  return (
    <form
      data-agent="prepare_network"
      aria-label={title}
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        onRun();
      }}
    >
      <h3>{title}</h3>
      <p className="muted">{about}</p>
      {children}
      {saved && (
        <p className="saved">
          In this network: {saved.source.name} {saved.source.version}
          {saved.created > 0 && `, ${saved.created} components`}
        </p>
      )}
      {!isThere && <p className="muted">Download the data above first.</p>}
      <div className="buttons">
        <button className="primary" disabled={!isThere || isBusy}>
          {saved ? "Run it again" : add}
        </button>
        {saved && (
          <button
            data-agent="prepare_network.remove"
            type="button"
            className="quiet"
            title={saved.created > 0 ? "Delete what it has added" : "Forget the options and the source. The values stay."}
            disabled={isBusy}
            onClick={() => prepare({ remove: [part] })}
          >
            Remove
          </button>
        )}
      </div>
    </form>
  );
}

interface Place {
  countries: string;
  country_by: string;
  bus_carrier: string;
}

/** At first, it is the same as in the other part. */
const usualPlace = (recipe: DataRecipe, saved: Demand | Plants | undefined): Place => {
  const options = saved ?? ((recipe.demand ?? recipe.power_plants)?.options as Demand | Plants | undefined);
  return {
    countries: options?.countries?.join(", ") ?? "",
    country_by: options?.country_by ?? usualColumn(recipe),
    bus_carrier: options?.bus_carrier ?? (recipe.bus_carriers.includes("AC") ? "AC" : (recipe.bus_carriers[0] ?? "AC")),
  };
};
const readPlace = ({ countries, country_by, bus_carrier }: Place) => ({ countries: readCountries(countries), country_by, bus_carrier });

/** Which buses it is about. */
function PlaceFields({ recipe, place, onChange }: { recipe: DataRecipe; place: Place; onChange: (next: Place) => void }) {
  const { country_columns: columns, bus_carriers: carriers } = recipe;
  const column = columns.find(({ name }) => name === place.country_by);
  return (
    <>
      {columns.length > 1 && (
        <Field label="Country of a bus" hint="The column or group that says it">
          <select data-agent="prepare_network.demand prepare_network.power_plants" value={place.country_by} onChange={(e) => onChange({ ...place, country_by: e.target.value })}>
            {columns.map(({ name }) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </Field>
      )}
      <Field
        label={column ? "Countries" : "Country"}
        hint={column ? "Codes such as DE, FR. Empty for all" : "A code such as DE. The buses do not say their country, so it is for all"}
      >
        <input
          data-agent="prepare_network.demand prepare_network.power_plants"
          required={!column}
          placeholder={column ? column.countries.join(", ") : ""}
          value={place.countries}
          onChange={(e) => onChange({ ...place, countries: e.target.value })}
        />
      </Field>
      {carriers.length > 1 && (
        <Field label="Buses" hint="Only those with this energy carrier">
          <select data-agent="prepare_network.demand prepare_network.power_plants" value={place.bus_carrier} onChange={(e) => onChange({ ...place, bus_carrier: e.target.value })}>
            {carriers.map((each) => (
              <option key={each}>{each}</option>
            ))}
          </select>
        </Field>
      )}
    </>
  );
}

export function DemandForm(props: FormProps) {
  const { recipe, prepare } = props;
  const saved = recipe.demand?.options as Demand | undefined;
  const [chosenPlace, setPlace] = useState<Place | null>(null);
  const place = chosenPlace ?? usualPlace(recipe, saved);
  const [year, setYear] = useState(String(saved?.year ?? 2019));
  const [scale, setScale] = useState(String(saved?.scale ?? 1));
  const [split, setSplit] = useState(saved?.split ?? (recipe.demand_buses.length > 0 ? "loads" : "equal"));
  const [shares, setShares] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(saved?.shares ?? {}).map(([bus, share]) => [bus, String(share)])),
  );
  const items = useStore((s) => s.items);
  const buses = items.filter(({ type, values, composite }) => type === "Bus" && !composite && (values.carrier ?? "AC") === place.bus_carrier);
  const run = () =>
    prepare({
      demand: {
        ...readPlace(place),
        year: Number(year),
        scale: Number(scale),
        split,
        // Another choice of buses can leave some behind.
        shares: split === "shares" ? Object.fromEntries(buses.flatMap(({ name }) => (shares[name] ? [[name, Number(shares[name])]] : []))) : null,
      },
    });
  return (
    <Part {...props} part="demand" title="Demand" about="Hourly demand for the snapshots, from the same dates of a year in the past." add="Add the demand" onRun={run}>
      <PlaceFields recipe={recipe} place={place} onChange={setPlace} />
      <Field label="Year of the data" hint="Hours are in UTC">
        <input data-agent="prepare_network.demand" type="number" min={2015} max={2025} required value={year} onChange={(e) => setYear(e.target.value)} />
      </Field>
      <Field label="Factor" hint="For a future demand, such as 1.3">
        <input data-agent="prepare_network.demand" type="number" min={0.001} step="any" required value={scale} onChange={(e) => setScale(e.target.value)} />
      </Field>
      <Field label="Split over the buses">
        <select data-agent="prepare_network.demand" value={split} onChange={(e) => setSplit(e.target.value as typeof split)}>
          <option value="loads">Like the loads that are there</option>
          <option value="equal">Equally, as new loads</option>
          <option value="shares">My own shares, as new loads</option>
        </select>
      </Field>
      {split === "shares" && (
        <fieldset className="shares">
          <legend>How much each bus gets, such as its population. Only the proportion counts.</legend>
          {buses.map(({ name }) => (
            <label key={name}>
              <span>{name}</span>
              <input data-agent="prepare_network.demand" type="number" min={0} step="any" value={shares[name] ?? ""} onChange={(e) => setShares({ ...shares, [name]: e.target.value })} />
            </label>
          ))}
        </fieldset>
      )}
    </Part>
  );
}

const WEATHER = ["onwind", "offwind", "solar", "ror"] as const;
const PROFILE_NAMES = { onwind: "Wind onshore", offwind: "Wind offshore", solar: "Solar", ror: "Run of river" };

export function PlantsForm(props: FormProps) {
  const { recipe, prepare } = props;
  const saved = recipe.power_plants?.options as Plants | undefined;
  const [chosenPlace, setPlace] = useState<Place | null>(null);
  const place = chosenPlace ?? usualPlace(recipe, saved);
  const [year, setYear] = useState(String(saved?.year ?? 2025));
  const [left, setLeft] = useState<ReadonlySet<string>>(
    () => new Set(saved?.technologies ? recipe.kinds.filter((kind) => !saved.technologies!.includes(kind)) : []),
  );
  const [chosen, setChosen] = useState<Record<string, string>>({});
  // The others follow the network, which can get a generator with a profile meanwhile.
  const profiles: Record<string, string> = Object.fromEntries(
    WEATHER.map((each) => [each, chosen[each] ?? (saved ? saved.profiles?.[each] : recipe.profiles[each]?.[0]) ?? ""]),
  );
  const run = () =>
    prepare({
      power_plants: {
        ...readPlace(place),
        year: Number(year),
        technologies: readKinds(recipe.kinds, left),
        // Only some of the keys are needed, which the generated type does not say.
        profiles: Object.fromEntries(Object.entries(profiles).filter(([, source]) => source)) as Plants["profiles"],
      },
    });
  return (
    <Part {...props} part="power_plants" title="Power plants" about="What runs in a year, added up for each technology at the nearest bus." add="Add the power plants" onRun={run}>
      <PlaceFields recipe={recipe} place={place} onChange={setPlace} />
      <Field label="Year">
        <input data-agent="prepare_network.power_plants" type="number" min={1950} max={2050} required value={year} onChange={(e) => setYear(e.target.value)} />
      </Field>
      <fieldset className="kinds">
        <legend>Technologies</legend>
        {recipe.kinds.map((kind) => (
          <label key={kind}>
            <input
              data-agent="prepare_network.power_plants"
              type="checkbox"
              checked={!left.has(kind)}
              onChange={({ target }) => {
                const next = new Set(left);
                if (target.checked) next.delete(kind);
                else next.add(kind);
                setLeft(next);
              }}
            />
            {kind}
          </label>
        ))}
      </fieldset>
      <p className="muted">Wind, sun and rivers need a profile over time. They take that of a generator in this network.</p>
      {WEATHER.filter((each) => !left.has(each)).map((each) => {
        const options = [...new Set([...(recipe.profiles[each] ?? []), ...(profiles[each] ? [profiles[each]] : [])])];
        return (
          <Field key={each} label={PROFILE_NAMES[each]}>
            <select data-agent="prepare_network.power_plants" value={profiles[each]} onChange={(e) => setChosen({ ...chosen, [each]: e.target.value })}>
              <option value="">{options.length > 0 ? "Leave it out" : "Left out, no profile here"}</option>
              {options.map((name) => (
                <option key={name} value={name}>
                  {`Like ${name}`}
                </option>
              ))}
            </select>
          </Field>
        );
      })}
    </Part>
  );
}

const ASIS = "";

export function CostsForm(props: FormProps) {
  const { recipe, prepare } = props;
  const saved = recipe.costs?.options as Costs | undefined;
  const [year, setYear] = useState(saved?.year ?? 2030);
  const [rate, setRate] = useState(String(Number(((saved?.discount_rate ?? 0.07) * 100).toFixed(4))));
  const [chosen, setChosen] = useState<Record<string, Technology | null>>(() => saved?.technologies ?? {});
  const run = () => prepare({ costs: { year, discount_rate: Number(rate) / 100, technologies: readTechnologies(recipe.carriers, chosen) } });
  return (
    <Part {...props} part="costs" title="Costs" about="Investment, running costs, efficiency and emissions of generators and stores, in euros." add="Set the costs" onRun={run}>
      <Field label="Year of the technology">
        <select data-agent="prepare_network.costs" value={year} onChange={(e) => setYear(Number(e.target.value) as typeof year)}>
          {COST_YEARS.map((each) => (
            <option key={each}>{each}</option>
          ))}
        </select>
      </Field>
      <Field label="Discount rate, %">
        <input data-agent="prepare_network.costs" type="number" min={0} max={100} step="any" required value={rate} onChange={(e) => setRate(e.target.value)} />
      </Field>
      {recipe.carriers.map(({ carrier, technology }) => (
        <Field key={carrier} label={carrier}>
          <select
            data-agent="prepare_network.costs"
            value={(carrier in chosen ? chosen[carrier] : technology) ?? ASIS}
            onChange={(e) => setChosen({ ...chosen, [carrier]: (e.target.value || null) as Technology | null })}
          >
            <option value={ASIS}>Leave as it is</option>
            {recipe.technologies.map((each) => (
              <option key={each}>{each}</option>
            ))}
          </select>
        </Field>
      ))}
    </Part>
  );
}
