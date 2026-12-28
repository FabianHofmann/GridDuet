import { ChevronsLeft, ChevronsRight, Library, ListTree } from "lucide-react";
import { useRef } from "react";
import { flushSync } from "react-dom";
import { useCommands } from "../core/commands";
import { withKeys } from "../core/keys";
import { foldLeft, LISTS, showList, useLeft, type List } from "../core/left";
import { goTo, useFocusRequest, useOpenRequest } from "../core/opened";
import { useTold } from "../core/view";
import { Slot } from "./Slot";

const FOLD = "Mod+B";
const CASES = "cases";
const isList = (id: string): id is List => id in LISTS;

/** Puts the cursor on what is shown of the cases. */
function focusCases() {
  document.querySelector<HTMLElement>(".cases .networks [aria-pressed=true]")?.focus();
  return true;
}

/** What to look at: the cases, and below them the groups or the components. It folds to a narrow strip. */
export function LeftPanel() {
  const { isFolded, list } = useLeft();
  const panel = useRef<HTMLDivElement>(null);
  /** The button that was pressed goes away, so the cursor moves to the one that undoes it. */
  const fold = (isFolded: boolean) => {
    const hadCursor = panel.current!.contains(document.activeElement);
    flushSync(() => foldLeft(isFolded));
    if (hadCursor) panel.current!.querySelector<HTMLElement>("[data-agent='open_panel.size']")?.focus();
  };
  useOpenRequest(
    (id) => id === CASES || isList(id),
    (id, size) => {
      if (isList(id)) showList(id);
      foldLeft(size === "folded");
    },
  );
  useFocusRequest(isFolded ? undefined : CASES, focusCases);
  useTold("left", { list, size: isFolded ? "folded" : "normal" });
  // data-agent: open_panel.panel open_panel.size
  useCommands([
    { title: "Cases", section: "Go to", words: "networks scenarios periods left", run: () => goTo(CASES) },
    {
      title: isFolded ? "Open the panel on the left" : "Fold the panel on the left",
      section: "View",
      words: "cases groups components hide sidebar",
      keys: [FOLD],
      run: () => fold(!isFolded),
    },
  ]);
  return (
    <div className="left" ref={panel} data-folded={isFolded}>
      {isFolded ? (
        <div className="strip" role="toolbar" aria-label="Panel on the left" aria-orientation="vertical">
          <button
            data-agent="open_panel.size"
            title={withKeys("Open the panel on the left", FOLD)}
            onClick={() => fold(false)}
          >
            <ChevronsRight /> Open
          </button>
          <button data-agent="open_panel.panel" title="Networks, scenarios and periods" onClick={() => goTo(CASES)}>
            <Library /> Cases
          </button>
          <button data-agent="open_panel.panel" title="Groups and components" onClick={() => goTo(list)}>
            <ListTree /> Network
          </button>
        </div>
      ) : (
        <button
          data-agent="open_panel.size"
          className="quiet icon fold-left"
          aria-label="Fold the panel on the left"
          title={withKeys("Fold", FOLD)}
          onClick={() => fold(true)}
        >
          <ChevronsLeft />
        </button>
      )}
      {/* It stays, because its commands also work while it is folded. */}
      <div className="left-lists" hidden={isFolded}>
        <Slot name="left" />
      </div>
    </div>
  );
}
