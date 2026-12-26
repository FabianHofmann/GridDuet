import { select } from "../../core/store";
import type { Chosen } from "./chosen";

/** What the numbers of an overview are about, and the way back to the whole network. */
export function Scope({ chosen }: { chosen: Chosen }) {
  return (
    <div className="scope">
      <strong title={chosen.name}>{chosen.name}</strong>
      {chosen.refs ? (
        <button data-agent="select show_overview.components" className="link" onClick={() => select([])}>
          Show the whole network
        </button>
      ) : (
        <small>Select something to see only that</small>
      )}
    </div>
  );
}
