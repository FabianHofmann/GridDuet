import { ArrowUp, Check, LoaderCircle, RotateCw, SquareArrowOutUpLeft, SquarePen, Square, X } from "lucide-react";
import { memo, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useQuestion } from "../../core/ask";
import type { ChatUpdate, Entry } from "../../core/generated";
import { useCommands } from "../../core/commands";
import { openPanel, useFocusRequest } from "../../core/opened";
import { useRight } from "../../core/right";
import { act, useStore } from "../../core/store";
import { inBlocks } from "./conversation";
import { ModelButton, ModelSettings } from "./ModelSettings";
import { ContextLine } from "./ContextLine";
import { SlashList, useSlash } from "./slash";
import { useConversation } from "./useConversation";
import "./chat.css";

/** Closer to the end than this, new text scrolls into view. */
const NEAR = 60;
/** How the address of a link starts that opens a view of the app, see `create_links`. */
const VIEW_LINK = "#view-";

function ideas(hasResults: boolean, selected: string | undefined): string[] {
  return [
    selected ? `What does ${selected} do in this network?` : "Give me an overview of this network",
    hasResults ? "When is the price highest, and why?" : "Optimize it and sum up the results",
    "Add a 500 MW wind farm where it helps most",
  ];
}

export default function ChatPanel(props: { visible: boolean }) {
  const isFolded = useRight((s) => s.isFolded);
  const visible = props.visible && !isFolded;
  const { conversation, tell } = useConversation();
  const [text, setText] = useState("");
  const [isChoosing, setIsChoosing] = useState(false);
  const session = useStore((s) => s.session!);
  const list = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const isAtEnd = useRef(true);
  const sent = useRef<string>(null);
  const entries = conversation?.entries ?? [];
  const working = conversation?.working ?? false;

  useLayoutEffect(() => {
    if (isAtEnd.current && list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [conversation, visible]);
  // The settings of the voice below take and give room.
  useEffect(() => {
    const { current } = list;
    if (!current) return;
    const observer = new ResizeObserver(() => {
      if (isAtEnd.current) current.scrollTop = current.scrollHeight;
    });
    observer.observe(current);
    return () => observer.disconnect();
  }, []);
  // The field grows with its text.
  useLayoutEffect(() => {
    if (!field.current) return;
    field.current.style.height = "auto";
    field.current.style.height = `${field.current.scrollHeight + 2}px`;
  }, [text, visible]);

  useFocusRequest(
    "agent",
    () => {
      field.current?.focus();
      return true;
    },
    visible,
  );

  const send = (message: string) => {
    if (!message.trim() || working || !conversation?.connected) return;
    isAtEnd.current = true;
    sent.current = message;
    tell({ send: message });
  };
  // Keep the text until the server has it, which does not take one while the agent works.
  const lastHuman = entries.findLast(({ kind }) => kind === "human");
  useEffect(() => {
    // React may call the function below later, when the ref is empty already.
    const message = sent.current;
    sent.current = null;
    // The new message can also come from another window, and then this one was not taken.
    if (message === null || lastHuman?.text !== message.trim()) return;
    setText((now) => (now === message ? "" : now));
  }, [lastHuman?.id]);
  // A question from another panel. If the agent cannot take it now, it waits in the field.
  const question = useQuestion((s) => s.question);
  const isLoaded = conversation !== null;
  useEffect(() => {
    if (question === null || !isLoaded) return;
    useQuestion.setState({ question: null });
    if (working || !conversation.connected) setText((now) => (now.trim() ? `${now}\n${question}` : question));
    else send(question);
  }, [question, isLoaded]);
  // data-agent: clear_chat clear_chat.keep_summary
  useCommands([
    {
      title: "New conversation",
      section: "View",
      words: "clear chat agent forget",
      slash: "clear",
      isDisabled: entries.length === 0,
      run: () => act("clear_chat"),
    },
    {
      title: "Shorten the conversation",
      section: "View",
      words: "compact chat agent context tokens summary",
      slash: "compact",
      isDisabled: entries.length === 0 || working,
      run: () => act("clear_chat", { keep_summary: true }),
    },
  ]);
  const slash = useSlash(text, setText);
  const onKeyDown = (event: KeyboardEvent) => {
    // With some keyboards, Enter first ends the word that is being composed.
    if (event.nativeEvent.isComposing || slash.onKeyDown(event)) return;
    if (event.key !== "Enter" || event.shiftKey) return;
    event.preventDefault();
    send(text);
  };

  const { selection } = session;
  const selected = selection.length === 1 ? `${selection[0]!.type} ${selection[0]!.name}` : undefined;
  const isWaiting = working && entries.at(-1)?.status !== "running";
  return (
    <div className="chat">
      <div
        className="messages"
        role="log"
        aria-label="Conversation"
        tabIndex={0}
        ref={list}
        onScroll={({ currentTarget: { scrollHeight, scrollTop, clientHeight } }) => {
          isAtEnd.current = scrollHeight - scrollTop - clientHeight < NEAR;
        }}
      >
        {conversation && !working && !entries.at(-1)?.needs_sign_in && <Readiness is={conversation.readiness} />}
        {conversation && entries.length === 0 && (
          <div className="welcome">
            <p>Ask about the network, or say what to change.</p>
            {ideas(session.results !== null, selected).map((idea) => (
              <button data-agent="conversation" key={idea} onClick={() => send(idea)}>
                {idea}
              </button>
            ))}
          </div>
        )}
        {inBlocks(entries).map((block) =>
          block[0]!.kind === "step" ? (
            <Steps key={block[0]!.id} steps={block} />
          ) : (
            <Message key={block[0]!.id} entry={block[0]!} />
          ),
        )}
        {conversation?.can_retry && (
          <button data-agent="conversation" className="again" onClick={() => tell({ retry: true })}>
            <RotateCw /> Try again
          </button>
        )}
        {isWaiting && (
          <p className="waiting muted" role="status">
            <Duet /> {conversation?.status ?? "Thinking …"}
          </p>
        )}
      </div>
      <SlashList {...slash} />
      <form
        data-agent="conversation"
        className="write"
        onSubmit={(event) => {
          event.preventDefault();
          if (!slash.runTyped()) send(text);
        }}
      >
        <textarea
          data-agent="conversation"
          ref={field}
          rows={1}
          {...slash.field}
          aria-label="Message to the agent"
          placeholder={selected ? `Ask about ${selected}` : "Ask or tell the agent, or type /"}
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
        />
        {working ? (
          <button data-agent="conversation" type="button" className="icon" aria-label="Stop" title="Stop" onClick={() => tell({ stop: true })}>
            <Square />
          </button>
        ) : (
          <button
            className="primary icon"
            aria-label="Send"
            title="Send (Enter)"
            disabled={!text.trim() || !conversation?.connected}
          >
            <ArrowUp />
          </button>
        )}
      </form>
      <ContextLine context={conversation?.context ?? null} />
      {isChoosing && <ModelSettings available={conversation?.models ?? []} />}
      <div className="chat-options">
        <label title="Changes of the agent wait until you apply them. Without this, they happen at once, and you can undo them.">
          <input
            data-agent="set_preview.on"
            type="checkbox"
            checked={session.preview}
            onChange={(event) => act("set_preview", { on: event.target.checked })}
          />{" "}
          Preview changes first
        </label>
        <ModelButton isOpen={isChoosing} onClick={() => setIsChoosing(!isChoosing)} />
        <button
          data-agent="clear_chat"
          className="quiet icon"
          aria-label="New conversation"
          title="New conversation (/clear)"
          disabled={entries.length === 0}
          onClick={() => act("clear_chat")}
        >
          <SquarePen />
        </button>
      </div>
    </div>
  );
}

/** Says before the first message if nobody would answer. It goes away by itself. */
function Readiness({ is }: { is: ChatUpdate["readiness"] }) {
  const { chat_model } = useStore((s) => s.session!);
  if (is === null || is === "ready") return null;
  if (is === "no model")
    return (
      <div className="error" role="status">
        <p>{chat_model.problem ?? "The local model does not answer."}</p>
      </div>
    );
  const isPi = chat_model.agent === "pi";
  if (is === "not installed")
    return (
      <div className="error" role="status">
        <p>The agent is {isPi ? "Pi" : "Claude Code"}, which is not installed on this computer.</p>
        <a data-agent="page" href={isPi ? "https://pi.dev" : "https://claude.com/claude-code"} target="_blank" rel="noreferrer">
          Get {isPi ? "Pi" : "Claude Code"}
        </a>
      </div>
    );
  if (isPi)
    return (
      <div className="error" role="status">
        <p>
          Pi is not signed in to a provider yet. Run <code>pi</code> in a terminal of your computer and type{" "}
          <code>/login</code>.
        </p>
      </div>
    );
  return (
    <div className="error" role="status">
      <p>The agent is not signed in yet. Open the terminal, where Claude Code starts and asks you to sign in.</p>
      <button data-agent="open_panel.panel" onClick={() => openPanel("terminal")}>
        Open the terminal
      </button>
    </div>
  );
}

const Message = memo(function Message({ entry }: { entry: Entry }) {
  if (entry.kind === "agent")
    return (
      <div className="answer">
        <Markdown
          remarkPlugins={[remarkGfm]}
          disallowedElements={["img"]}
          components={{
            a: ({ href, children }) =>
              href?.startsWith(VIEW_LINK) ? (
                <button data-agent="open_link" className="view-link" onClick={() => act("open_link", { link: href })}>
                  <SquareArrowOutUpLeft aria-hidden="true" />
                  {children}
                </button>
              ) : (
                <a data-agent="conversation" href={href} target="_blank" rel="noreferrer">
                  {children}
                </a>
              ),
          }}
        >
          {entry.text}
        </Markdown>
      </div>
    );
  return (
    <div className={entry.kind} role={entry.kind === "error" ? "alert" : undefined}>
      {entry.text}
      {entry.needs_sign_in && (
        <>
          <p>Open the terminal. Claude Code starts there and asks you to sign in.</p>
          <button data-agent="open_panel.panel" onClick={() => openPanel("terminal")}>Open the terminal</button>
        </>
      )}
    </div>
  );
});

/** Two dots that take turns, like you and the agent. */
const Duet = () => (
  <span className="duet" aria-hidden="true">
    <i />
    <i />
  </span>
);

const ICONS = {
  running: <LoaderCircle className="spin" />,
  done: <Check />,
  failed: <X />,
};

function Steps({ steps }: { steps: Entry[] }) {
  const last = steps.at(-1)!;
  const line = (step: Entry) => (
    <span className="step" data-status={step.status}>
      {ICONS[step.status ?? "done"]} {step.text}
    </span>
  );
  if (steps.length === 1) return <div className="steps">{line(last)}</div>;
  return (
    <details className="steps">
      <summary>
        {last.status === "running" ? line(last) : <span>{steps.length} steps</span>}
      </summary>
      {steps.map((step) => (
        <div key={step.id}>{line(step)}</div>
      ))}
    </details>
  );
}
