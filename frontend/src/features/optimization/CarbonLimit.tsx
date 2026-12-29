import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { create } from "zustand";
import { callAction } from "../../core/api";
import { startDraft, takenNames, NEW_COMPONENT } from "../../core/draft";
import type { Item } from "../../core/generated";
import { goTo } from "../../core/opened";
import { attempt, select, useStore } from "../../core/store";
import { typicalFactor } from "./emissions";

const useOpen = create<{ isOpen: boolean }>(() => ({ isOpen: false }));
const close = () => useOpen.setState({ isOpen: false });

/** Start a limit for CO2, from every view. */
export function addCarbonLimit() {
  useOpen.setState({ isOpen: true });
  goTo("optimization");
}

/** What the network burns, with the emissions of each if they are known. */
function useFuels(): Map<string, Item | null> {
  const items = useStore((s) => s.items);
  return useMemo(() => {
    const carriers = new Map(items.flatMap((item) => (item.type === "Carrier" ? [[item.name, item] as const] : [])));
    const names = items.flatMap(({ type, values }) => (type === "Generator" && values.carrier ? [String(values.carrier)] : []));
    // What is stored counts as well, if it has emissions.
    for (const [name, { values }] of carriers) if (Number(values.co2_emissions ?? 0) !== 0) names.push(name);
    return new Map([...new Set(names)].sort().map((name) => [name, carriers.get(name) ?? null]));
  }, [items]);
}

/** One number for the limit, and what each fuel emits, because the limit needs both. */
export function CarbonLimit() {
  const isOpen = useOpen((s) => s.isOpen);
  const network = useStore((s) => s.session!.network.id);
  const before = useRef(network);
  useEffect(() => {
    if (before.current !== network) close();
    before.current = network;
  }, [network]);
  return isOpen && <Form />;
}

function Form() {
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
  const fuels = useFuels();
  const [amount, setAmount] = useState("");
  const [typed, setTyped] = useState<Record<string, string>>({});
  useEffect(() => field.current?.focus(), []);

  const factorOf = (name: string) => typed[name] ?? String(fuels.get(name)?.values.co2_emissions ?? 0);
  const names = [...fuels.keys()];
  const emitsNothing = names.every((name) => !Number(factorOf(name)));
  const typical = names.filter((name) => !Number(factorOf(name)) && typicalFactor(name) !== null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const taken = takenNames(useStore.getState().items);
    let name = "CO2 limit";
    for (let i = 2; taken.has(name); i++) name = `CO2 limit ${i}`;
    const changed = names
      .filter((name) => Number(factorOf(name)) !== Number(fuels.get(name)?.values.co2_emissions ?? 0))
      .map((name) => ({ type: "Carrier" as const, name, values: { co2_emissions: Number(factorOf(name)) } }));
    const known = changed.filter(({ name }) => fuels.get(name));
    const values = { type: "primary_energy", carrier_attribute: "co2_emissions", sense: "<=", constant: Number(amount) };
    const isDone = await attempt(async () => {
      // First, so that the limit has something to count.
      if (known.length > 0) await callAction("update_components", { components: known });
      await callAction("create_components", {
        components: [...changed.filter(({ name }) => !fuels.get(name)), { type: "GlobalConstraint", name, values }],
      });
    });
    if (!isDone) return;
    close();
    select([{ type: "GlobalConstraint", name }]);
  };

  return (
    <form className="carbon-limit" aria-label="New CO2 limit" data-agent="create_components update_components" onSubmit={submit}>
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
            onClick={() => setTyped({ ...typed, ...Object.fromEntries(typical.map((name) => [name, String(typicalFactor(name))])) })}
          >
            Use typical values for {typical.join(", ")}
          </button>
        )}
        {emitsNothing && <p className="warning-text">Nothing emits CO2 yet, so the limit would hold back nothing.</p>}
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
            goTo(NEW_COMPONENT);
          }}
        >
          Another kind of limit
        </button>
      </div>
    </form>
  );
}
