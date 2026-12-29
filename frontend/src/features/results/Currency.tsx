import { useState } from "react";
import { act, useStore } from "../../core/store";

export const useCurrency = () => useStore((s) => s.session!.currency);

/** What costs are in. A click says it, or changes it. */
export function Currency({ isEditable }: { isEditable: boolean }) {
  const currency = useCurrency();
  const [text, setText] = useState<string | null>(null);
  if (!isEditable) return currency;
  if (text === null)
    return (
      <button
        data-agent="set_currency"
        className="link"
        title={currency ? "Change the currency" : "The network does not say which currency its costs are in"}
        onClick={() => setText(currency ?? "")}
      >
        {currency ?? "currency not set"}
      </button>
    );
  const save = () => {
    const next = text.trim() || null;
    if (next !== currency) void act("set_currency", { currency: next });
    setText(null);
  };
  return (
    <input
      data-agent="set_currency.currency"
      className="currency"
      aria-label="Currency"
      placeholder="Such as EUR"
      autoFocus
      maxLength={20}
      value={text}
      onChange={(e) => setText(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === "Enter") save();
        if (e.key !== "Escape") return;
        e.stopPropagation();
        setText(null);
      }}
      onBlur={save}
    />
  );
}
