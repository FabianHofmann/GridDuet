import { useEffect, useRef, type ReactNode } from "react";
import { useNetworkSettings } from "./network";

export const Setting = (props: { label: string; hint?: string; children: ReactNode }) => (
  <label>
    <span>
      {props.label}
      {props.hint && <small>{props.hint}</small>}
    </span>
    {props.children}
  </label>
);

export const count = (value: number) => value.toLocaleString("en");

/** Saves when one leaves it or presses Enter, and goes back if the server refuses. */
export function useTyping(shown: string, save: (typed: string) => Promise<boolean>) {
  const ref = useRef<HTMLInputElement>(null);
  /** What the field had before anyone typed, or what was sent last. */
  const start = useRef(shown);
  const latest = useRef(shown);
  latest.current = shown;
  const found = useNetworkSettings((s) => s.found);
  const isTyped = (field: HTMLInputElement) =>
    field.validity.badInput || field.value.trim() !== start.current;
  const put = (field: HTMLInputElement) => {
    field.value = start.current = latest.current;
  };
  // The server may not have taken it as typed, an undo has taken it back, or the agent has
  // changed it. Only what someone types now stays.
  useEffect(() => {
    const field = ref.current;
    if (field && (field !== document.activeElement || !isTyped(field))) put(field);
  }, [found, shown]);
  return {
    ref,
    defaultValue: shown,
    onKeyDown: (e: React.KeyboardEvent<HTMLInputElement>) => {
      if (e.key === "Enter") e.currentTarget.blur();
      if (e.key === "Escape") put(e.currentTarget);
    },
    onBlur: async ({ currentTarget: field }: React.FocusEvent<HTMLInputElement>) => {
      if (!isTyped(field)) return put(field);
      const typed = field.value.trim();
      const isBad = field.validity.badInput;
      // It is sent, so it does not count as typed any more. The field can still have the
      // cursor, if another window came to the front.
      if (!isBad) start.current = typed;
      if (!isBad && (await save(typed))) return;
      // Unless someone types there again.
      if (field !== document.activeElement || field.value.trim() === typed) put(field);
      else start.current = latest.current;
    },
  };
}

export function Amount(props: {
  value: number | null;
  placeholder: string;
  isWhole?: boolean;
  onSave: (value: number | null) => Promise<boolean>;
}) {
  const { value, onSave } = props;
  const typing = useTyping(value === null ? "" : String(value), (typed) =>
    onSave(typed === "" ? null : Number(typed)),
  );
  return (
    <input
      data-agent="set_optimization_settings.grouped_hours set_optimization_settings.rolling_horizon set_optimization_settings.committable_big_m set_optimization_settings.objective_scaling set_optimization_settings.transmission_losses"
      type="number"
      min={0}
      step={props.isWhole ? 1 : "any"}
      placeholder={props.placeholder}
      {...typing}
    />
  );
}
