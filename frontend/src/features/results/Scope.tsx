import { MoreHorizontal, Pencil } from "lucide-react";
import { editSelected } from "../../core/edit";
import { withKeys } from "../../core/keys";
import { openMenu } from "../../core/menu";
import { select, useStore } from "../../core/store";
import type { Chosen } from "./chosen";

/** What the numbers of an overview are about, what to do with it, and the way back to the whole network. */
export function Scope({ chosen }: { chosen: Chosen }) {
  const selection = useStore((s) => s.session!.selection);
  return (
    <div className="scope">
      <div>
        <strong title={chosen.name}>{chosen.name}</strong>
        {selection.length > 0 && (
          <>
            <button
              data-agent="show_table edit_composite"
              className="quiet icon"
              aria-label="Edit the selection"
              title={withKeys("Edit", "Mod+E")}
              onClick={editSelected}
            >
              <Pencil />
            </button>
            <button
              data-agent="step"
              className="quiet icon"
              aria-label="More for the selection"
              title="More, also with a right-click on a component"
              onClick={({ currentTarget }) => {
                // Keys have no place in the window, but the button has one.
                const { left, bottom } = currentTarget.getBoundingClientRect();
                openMenu({ clientX: left, clientY: bottom, preventDefault: () => {} }, selection, () => {});
              }}
            >
              <MoreHorizontal />
            </button>
          </>
        )}
      </div>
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
