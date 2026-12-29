import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { create } from "zustand";
import { callAction } from "../../core/api";
import { startDraft, takenNames } from "../../core/draft";
import type { Item } from "../../core/generated";
import { goTo, useOpened } from "../../core/opened";
import { attempt, select, useStore } from "../../core/store";
import { typicalFactor } from "../../core/technology";
import { BURN, storesOfCarbon, type Stores } from "./emissions";

interface Typed {
  amount: string;
  /** By energy carrier. */
  factors: Record<string, string>;
}

const NOTHING: Typed = { amount: "", factors: {} };
/** What is typed stays while one looks something up in another view. `asked` counts how often it was opened. */
const useOpen = create<{ isOpen: boolean; network: number | null; asked: number; typed: Typed }>(() => ({ isOpen: false, network: null, asked: 0, typed: NOTHING }));
const close = () => useOpen.setState({ isOpen: false, typed: NOTHING });

/** Start a limit for CO2, from every view. */
export function addCarbonLimit() {
  goTo("optimization");
  const { id } = useStore.getState().session!.network;
  useOpen.setState(({ asked, network, typed }) => ({ isOpen: true, network: id, asked: asked + 1, typed: network === id ? typed : NOTHING }));
}

/**
 * What the network burns, with the emissions of each if they are known. If the limit
 * counts what comes to a store of CO2, the fuels that bring it there must not count as well.
 */
function useFuels({ carriers: stores, isCounted, tracked }: Stores, typed: Typed["factors"]): Map<string, Item | null> {
  const items = useStore((s) => s.items);
  return useMemo(() => {
    const carriers = new Map(items.flatMap((item) => (item.type === "Carrier" ? [[item.name, item] as const] : [])));
    const burnt = items.flatMap(({ type, values }) => (BURN.has(type) && values.carrier ? [String(values.carrier)] : []));
    const names = burnt.filter((name) => !tracked.includes(name) || name in typed);
    if (isCounted) names.push(...stores);
    // Others count as well, if they have emissions.
    for (const [name, { values }] of carriers) if (Number(values.co2_emissions ?? 0) !== 0) names.push(name);
    return new Map([...new Set(names)].sort().map((name) => [name, carriers.get(name) ?? null]));
  }, [items, stores, isCounted, tracked, typed]);
}

/** One number for the limit, and what each fuel emits, because the limit needs both. */
export function CarbonLimit() {
  const { isOpen, network: before } = useOpen();
  const network = useStore((s) => s.session!.network.id);
  // What is typed is about the fuels of one network.
  const isOfOther = isOpen && before !== network;
  useEffect(() => {
    if (isOfOther) close();
  }, [isOfOther]);
  return isOpen && !isOfOther && <Form />;
}

const named = (items: Item[]) =>
  items.length > 3 ? `${items.length} generators` : items.map(({ name }) => name).join(", ");

function Form() {
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
  const items = useStore((s) => s.items);
  const periods = useStore((s) => s.session!.parts.periods);
  const stores = useMemo(() => storesOfCarbon(items, periods), [items, periods]);
  const { asked, typed: { amount, factors: typed } } = useOpen();
  const fuels = useFuels(stores, typed);
  const setAmount = (amount: string) => useOpen.setState({ typed: { amount, factors: typed } });
  const setTyped = (factors: Typed["factors"]) => useOpen.setState({ typed: { amount, factors } });
  const [isBusy, setBusy] = useState(false);
  useEffect(() => {
    field.current?.focus();
    // The tab of the view must not take the cursor.
    useOpened.setState({ focus: null });
  }, [asked]);

  const factorOf = (name: string) => typed[name] ?? String(fuels.get(name)?.values.co2_emissions ?? 0);
  const names = [...fuels.keys()];
  const partly = stores.partly.filter((name) => typicalFactor(name) !== null || Number(factorOf(name)) !== 0);
  const hidden = stores.tracked.filter((name) => !fuels.has(name));
  const emitsNothing = names.every((name) => !Number(factorOf(name)));
  // They would count twice what already comes to a store.
  const typical = stores.carriers.length ? [] : names.filter((name) => !Number(factorOf(name)) && typicalFactor(name) !== null);

  /** Power plants without a loss, which real ones have. What only supplies a bus with fuel burns nothing. */
  const lossless = useMemo(() => {
    const carriers = new Map(items.flatMap(({ type, name, values }) => (type === "Bus" ? [[name, String(values.carrier ?? "AC")]] : [])));
    return items.filter(({ type, values, series_attributes }) => {
      if (type !== "Generator" || Number(values.efficiency ?? 1) !== 1 || series_attributes?.includes("efficiency")) return false;
      const [fuel, at] = [String(values.carrier), carriers.get(String(values.bus)) ?? "AC"];
      return Number(factorOf(fuel)) !== 0 && at !== fuel && !fuels.has(at);
    });
  }, [items, fuels, typed]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (isBusy) return;
    setBusy(true);
    const taken = takenNames(useStore.getState().items);
    let name = "CO2 limit";
    for (let i = 2; taken.has(name); i++) name = `CO2 limit ${i}`;
    const changed = names
      .filter((name) => Number(factorOf(name)) !== Number(fuels.get(name)?.values.co2_emissions ?? 0))
      .map((name) => ({ type: "Carrier" as const, name, values: { co2_emissions: Number(factorOf(name)) } }));
    const known = changed.filter(({ name }) => fuels.get(name));
    const values = { type: "primary_energy", carrier_attribute: "co2_emissions", sense: "<=", constant: Number(amount) };
    // In one step, so that one undo takes back all of it.
    const isDone = await attempt(() =>
      callAction("create_components", {
        components: [...changed.filter(({ name }) => !fuels.get(name)), { type: "GlobalConstraint", name, values }],
        ...(known.length > 0 && { updates: known }),
      }),
    );
    setBusy(false);
    if (!isDone) return;
    close();
    select([{ type: "GlobalConstraint", name }]);
  };

  return (
    <form className="carbon-limit" aria-label="New CO2 limit" data-agent="create_components.updates" onSubmit={submit}>
      <label htmlFor={`${id}-amount`}>
        <span>
          At most
          <small className="muted">In all snapshots together</small>
        </span>
        <span className="with-unit">
          <input data-agent="step" id={`${id}-amount`} ref={field} type="number" min={0} step="any" required value={amount} onChange={(e) => setAmount(e.target.value)} />
          t CO2
        </span>
      </label>
      <fieldset>
        <legend>What each fuel emits, in t CO2 per MWh of fuel</legend>
        {stores.isCounted && (
          <p className="muted">
            This network brings CO2 to a store ({stores.carriers.join(", ")}). With −1, the limit counts what is added there.
            {hidden.length > 0 && ` ${hidden.join(", ")} would count twice, so ${hidden.length === 1 ? "it is" : "they are"} not listed.`}
            {partly.length > 0 && ` Only a part of ${partly.join(", ")} brings its CO2 there, and would count twice with a value here.`} Set only fuels that bring
            nothing there.
          </p>
        )}
        {!stores.isCounted && stores.carriers.length > 0 && (
          <p className="muted">
            This network has stores for CO2 ({stores.carriers.join(", ")}). If one of them is for the CO2 that gets to the air, set it to −1, and leave the fuels
            that bring theirs there at 0. Else they would count twice. A store for CO2 that is kept out of the air stays at 0.
          </p>
        )}
        {names.length === 0 && <p className="muted">There are no generators with a technology yet.</p>}
        {names.map((name) => (
          <label key={name} htmlFor={`${id}-${name}`}>
            <span>{name}</span>
            <input data-agent="step" id={`${id}-${name}`} type="number" step="any" required value={factorOf(name)} onChange={(e) => setTyped({ ...typed, [name]: e.target.value })} />
          </label>
        ))}
        {typical.length > 0 && (
          <button
            data-agent="step"
            type="button"
            title="From the technology data of PyPSA, without what is emitted before the fuel is burnt"
            onClick={() => {
              // The button goes away.
              document.getElementById(`${id}-${typical[0]}`)?.focus();
              setTyped({ ...typed, ...Object.fromEntries(typical.map((name) => [name, String(typicalFactor(name))])) });
            }}
          >
            Use typical values for {typical.join(", ")}
          </button>
        )}
        {emitsNothing && <p className="warning-text">Nothing emits CO2 yet, so the limit would hold back nothing.</p>}
        {lossless.length > 0 && (
          <p className="warning-text">
            {named(lossless)} burn{lossless.length === 1 && "s"} fuel with an <b>efficiency</b> of 1, so the limit counts less than a real plant emits. Set the
            efficiency in the table.
          </p>
        )}
      </fieldset>
      <div className="actions">
        <button className="primary">Add the limit</button>
        <button data-agent="step" type="button" onClick={close}>
          Cancel
        </button>
        <button
          data-agent="create_components"
          type="button"
          className="link"
          onClick={() => {
            close();
            startDraft("GlobalConstraint", [], { sense: "<=" });
          }}
        >
          Another kind of limit
        </button>
      </div>
    </form>
  );
}
