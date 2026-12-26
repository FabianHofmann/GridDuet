import { ArrowLeft, MessageCircleQuestion } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { askAgent } from "../../../core/ask";
import type { Explanation, Finding, PriceDrivers, Ref, SelectArgs } from "../../../core/generated";
import { choose, select, useStore } from "../../../core/store";
import { useTold } from "../../../core/view";
import { format, shortTime } from "../../../ui/scale";
import type { Chosen } from "../chosen";
import { useChosen } from "../useChosen";
import { useResult } from "../useResult";
import { AddToReport } from "../report/AddToReport";
import { named } from "./named";
import "./explain.css";

const number = (value: unknown) => (typeof value === "number" ? value : 0);
const TOPICS = { price: "Price", operation: "Why it runs like this", capacity: "Why this capacity" };

/** What drives the results of the selection, now or in the whole period. */
export function ExplainPanel({ visible }: { visible: boolean }) {
  const results = useStore((s) => s.results);
  if (!visible) return null;
  if (!results)
    return <p className="explain muted">Optimize the network first. Then this says what drives a result.</p>;
  return <Explain />;
}

function Explain() {
  const chosen = useChosen();
  const moment = useStore((s) => s.moment);
  const snapshot = moment?.index ?? null;
  const { data, isCurrent } = useResult("explain_result", { components: chosen.refs, snapshot });
  useTold("explain", { snapshot });
  if (!data) return null;
  return (
    <div className="explain" data-waiting={!isCurrent}>
      <header>
        <Back />
        <h2>{chosen.name}</h2>
        <span className="muted">{data.snapshot ? shortTime(data.snapshot) : "Whole period"}</span>
        {data.outdated && <span className="warning">outdated</span>}
      </header>
      {(!chosen.refs || !moment) && (
        <p className="muted">
          {moment ? "Select something" : chosen.refs ? "Click a time in a chart" : "Click a time in a chart, or select something,"} to see what
          drives it.
        </p>
      )}
      <Answer data={data} />
      <AddToReport block={{ kind: "explanation", components: chosen.refs, snapshot }} />
      <AskWhy chosen={chosen} data={data} />
    </div>
  );
}

/** What drives a result, without anything to change or ask. */
export function Answer({ data }: { data: Explanation }) {
  return (
    <>
      {data.note && <p className="muted">{data.note}</p>}
      {data.components.map(({ type, name, topic, findings }) => (
        <section key={`${type}/${name}/${topic}`}>
          <h3>{data.components.some((other) => other.name !== name) ? `${name}: ${TOPICS[topic].toLowerCase()}` : TOPICS[topic]}</h3>
          <Findings findings={findings} />
        </section>
      ))}
      {data.left_out > 0 && (
        <p className="muted">
          These are the largest. {data.left_out.toLocaleString()} more {data.left_out === 1 ? "is" : "are"} selected.
        </p>
      )}
      {data.price && <Price price={data.price} isMoment={data.snapshot !== null} />}
      {data.components.length === 0 && !data.price && !data.note && <p className="muted">There is nothing to explain here.</p>}
    </>
  );
}

function Price({ price, isMoment }: { price: PriceDrivers; isMoment: boolean }) {
  const { setters } = price;
  const largest = Math.max(...setters.map((s) => Math.abs(number(isMoment ? s.amount : s.share))), 1e-9);
  return (
    <section>
      <h3>
        {isMoment ? "Price" : "Mean price"} in {price.place}
      </h3>
      <p className="explain-price">
        {format(number(price.price), 2)} <small>{price.unit}</small>
      </p>
      {setters.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>{isMoment ? "What would serve one more" : "What sets it"}</th>
              <th className="number">{isMoment ? "Cost" : "Mean cost"}</th>
              <th className="number">{isMoment ? "In the price" : "Of the time"}</th>
            </tr>
          </thead>
          <tbody>
            {setters.map(({ type, name, color, label, change, cost, amount, share }) => {
              const part = number(isMoment ? amount : share);
              return (
                <tr key={`${type}/${name}`}>
                  <td>
                    <button data-agent="select" className="link" title={`Select this ${type} (${label})`} onClick={() => go([{ type, name }])}>
                      <i className="dot" style={{ background: color }} /> {name}
                    </button>
                    <i className="bar" style={{ width: `${(Math.abs(part) / largest) * 100}%`, background: color, opacity: part < 0 ? 0.35 : 1 }} />
                  </td>
                  <td className="number">
                    {isMoment && <small>{format(number(change), 2)} × </small>}
                    {format(number(cost), 2)}
                  </td>
                  <td className="number">{isMoment ? format(part, 2) : `${format(part * 100)} %`}</td>
                </tr>
              );
            })}
            {price.others > 0 && (
              <tr className="muted">
                <td colSpan={2}>{price.others.toLocaleString()} more</td>
                <td className="number">{format(number(price.rest), 2)}</td>
              </tr>
            )}
          </tbody>
        </table>
      )}
      <Findings findings={price.findings} />
    </section>
  );
}

export const Findings = ({ findings }: { findings: Finding[] }) => (
  <ul>
    {findings.map(({ text, components }) => (
      <li key={text}>
        {named(text.replaceAll(" %", "\u00a0%"), components).map((piece, i) =>
          typeof piece === "string" ? (
            piece
          ) : (
            <button data-agent="select" key={i} className="link name" title={`Select this ${piece.type}`} onClick={() => go([piece])}>
              {piece.name}
            </button>
          ),
        )}
      </li>
    ))}
  </ul>
);

/** Where the way along the causes has come from. */
const past: SelectArgs[] = [];
/** What the last step has selected. Any other selection starts a new way. */
let last = "";

const keyOf = (refs: Ref[]) => JSON.stringify(refs.map(({ type, name }) => [type, name]));

/** Follow a cause to the component behind it. */
function go(components: Ref[]) {
  const { selected_components, selected_groups, selection } = useStore.getState().session!;
  if (keyOf(selection) !== last) past.length = 0;
  past.push({ components: selected_components.map(({ type, name }) => ({ type, name })), groups: selected_groups });
  last = keyOf(components);
  select(components);
}

function Back() {
  const selection = useStore((s) => s.session!.selection);
  if (past.length === 0 || keyOf(selection) !== last) return null;
  const back = () => {
    const before = past.pop()!;
    last = past.length ? keyOf(before.components ?? []) : "";
    choose({ ...before, mode: "replace" });
  };
  return (
    <button data-agent="select" className="quiet icon" aria-label="Back" title="Back to what was explained before" onClick={back}>
      <ArrowLeft />
    </button>
  );
}

function AskWhy({ chosen, data }: { chosen: Chosen; data: Explanation }) {
  const when = data.snapshot ? `at ${shortTime(data.snapshot)}` : "in the whole period";
  const what = chosen.refs ? chosen.name : "the whole network";
  const usual = data.components.length ? `What drives ${what} ${when}?` : `What drives the price of ${what} ${when}?`;
  return <Ask about={`${what} ${when}`} usual={usual} />;
}

/** Ask the agent about what a panel explains: the usual question, or one of the user. */
export function Ask({ about, usual }: { about: string; usual: string }) {
  const [text, setText] = useState("");
  const field = useRef<HTMLTextAreaElement>(null);
  useEffect(() => setText(""), [usual]);
  const ask = () => {
    const own = text.trim();
    askAgent(own ? `About ${about}: ${own}` : usual);
  };
  return (
    <form
      data-agent="conversation"
      className="explain-ask"
      onSubmit={(event) => {
        event.preventDefault();
        ask();
      }}
    >
      <textarea
        data-agent="conversation"
        ref={field}
        rows={2}
        aria-label="Question about this"
        placeholder={usual}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
          event.preventDefault();
          ask();
        }}
      />
      <button className="primary">
        <MessageCircleQuestion /> Ask the agent
      </button>
    </form>
  );
}
