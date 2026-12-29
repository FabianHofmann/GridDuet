import { Cpu } from "lucide-react";
import { useEffect, useState } from "react";
import { act, useStore } from "../../core/store";

export function ModelButton({ isOpen, onClick }: { isOpen: boolean; onClick: () => void }) {
  const { agent, local, model } = useStore((s) => s.session!.chat_model);
  const name = local ? model || "Local model" : agent === "pi" ? model || "Pi" : "Claude";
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
export function ModelSettings({ available }: { available: string[] }) {
  const { agent, local, address, model, few_tools } = useStore((s) => s.session!.chat_model);
  const names = model && !available.includes(model) ? [model, ...available] : available;
  const source = local ? "local" : agent;
  return (
    <section className="model-settings" aria-label="Model">
      <label className="field">
        Answers come from
        <select
          data-agent="set_chat_model.local set_chat_model.agent"
          value={source}
          onChange={({ target: { value } }) =>
            act("set_chat_model", value === "local" ? { local: true } : { local: false, agent: value as typeof agent })
          }
        >
          <option value="claude_code">Claude</option>
          <option value="local">A local model</option>
          <option value="pi">Another provider, through Pi</option>
        </select>
      </label>
      {local && <Address address={address} />}
      {source !== "claude_code" && (
          <label className="field">
            Model
            <select
              data-agent="set_chat_model.model"
              value={model}
              disabled={names.length === 0}
              onChange={(event) => act("set_chat_model", { model: event.target.value })}
            >
              {local ? (
                !model && (
                  <option value="" disabled>
                    {names.length === 0 ? "None found" : "Choose a model"}
                  </option>
                )
              ) : (
                <option value="">The usual one of Pi</option>
              )}
              {names.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
      )}
      {local && (
        <>
          <label className="field">
            Program that runs it
            <select
              data-agent="set_chat_model.agent"
              value={agent}
              onChange={(event) => act("set_chat_model", { agent: event.target.value as typeof agent })}
            >
              <option value="claude_code">Claude Code</option>
              <option value="pi">Pi</option>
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
