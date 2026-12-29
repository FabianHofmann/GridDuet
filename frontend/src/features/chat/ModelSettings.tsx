import { Cpu } from "lucide-react";
import { useEffect, useState } from "react";
import { act, useStore } from "../../core/store";

export function ModelButton({ isOpen, onClick }: { isOpen: boolean; onClick: () => void }) {
  const { local, model } = useStore((s) => s.session!.chat_model);
  const name = local ? model || "Local model" : "Claude";
  return (
    <button
      data-agent="step"
      className="quiet model"
      aria-label={`Model: ${name}`}
      title={`${name} answers. Choose another model`}
      aria-expanded={isOpen}
      onClick={onClick}
    >
      <Cpu /> <span>{name}</span>
    </button>
  );
}

/** Who answers in the chat. It counts from the next message on. */
export function ModelSettings() {
  const { local, address, model, few_tools, available } = useStore((s) => s.session!.chat_model);
  const names = model && !available.includes(model) ? [model, ...available] : available;
  return (
    <section className="model-settings" aria-label="Model">
      <label className="field">
        Answers come from
        <select
          data-agent="set_chat_model.local"
          value={local ? "local" : "claude"}
          onChange={(event) => act("set_chat_model", { local: event.target.value === "local" })}
        >
          <option value="claude">Claude</option>
          <option value="local">A local model</option>
        </select>
      </label>
      {local && (
        <>
          <Address address={address} />
          <label className="field">
            Model
            <select
              data-agent="set_chat_model.model"
              value={model}
              disabled={names.length === 0}
              onChange={(event) => act("set_chat_model", { model: event.target.value })}
            >
              {!model && (
                <option value="" disabled>
                  {names.length === 0 ? "None found" : "Choose a model"}
                </option>
              )}
              {names.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
          <label title="It looks up the other tools when it needs them. Turn this off for a model that reads 64,000 tokens or more at once.">
            <input
              data-agent="set_chat_model.few_tools"
              type="checkbox"
              checked={few_tools}
              onChange={(event) => act("set_chat_model", { few_tools: event.target.checked })}
            />{" "}
            Start with few tools, to save memory
          </label>
          <p className="muted">
            Local models make more mistakes than Claude, above all in long tasks. Keep the preview on.
          </p>
        </>
      )}
    </section>
  );
}

function Address({ address }: { address: string }) {
  const [text, setText] = useState(address);
  useEffect(() => setText(address), [address]);
  const save = () => {
    if (text.trim() !== address) void act("set_chat_model", { address: text });
  };
  return (
    <label className="field">
      Server, such as Ollama or LM Studio
      <input
        data-agent="set_chat_model.address"
        value={text}
        spellCheck={false}
        onChange={(event) => setText(event.target.value)}
        onBlur={save}
        onKeyDown={(event) => event.key === "Enter" && save()}
      />
    </label>
  );
}
