import type { ChatUpdate } from "../../core/generated";
import { describeContext } from "./context";

/** How much the model has to read for each step, as it has counted it. */
export function ContextLine({ context }: { context: ChatUpdate["context"] }) {
  if (!context) return null;
  const { text, title, share, isNearLimit } = describeContext(context);
  return (
    <div className="context" role="group" aria-label="Context of the agent" title={title} data-near-limit={isNearLimit}>
      {share !== null && (
        <span className="gauge" aria-hidden="true">
          <i style={{ width: `${share * 100}%` }} />
        </span>
      )}
      <span>{text}</span>
    </div>
  );
}
