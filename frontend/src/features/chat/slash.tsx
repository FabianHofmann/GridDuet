import { useEffect, useState, type KeyboardEvent } from "react";
import { allCommands, type Command } from "../../core/commands";
import { findSlash } from "./findSlash";

const LIST = "slash-commands";

/** What a slash at the start of a message offers. Any feature can add one, see `slash` of a command. */
export function useSlash(text: string, setText: (text: string) => void) {
  const [picked, setPicked] = useState(0);
  const [closedAt, setClosedAt] = useState<string | null>(null);
  const found = closedAt === text ? [] : findSlash(text, allCommands());
  // What was picked or closed counts for this text only.
  const [lastText, setLastText] = useState(text);
  if (lastText !== text) {
    setLastText(text);
    setClosedAt(null);
    setPicked(0);
  }
  // A command tells only after this render if it is disabled now.
  const [, setSeen] = useState("");
  useEffect(() => {
    setSeen(found.length === 0 ? "" : findSlash(text, allCommands()).map((c) => `${c.slash}${c.isDisabled}`).join());
  });
  const at = Math.min(picked, found.length - 1);
  const run = (command: Command | undefined) => {
    if (!command || command.isDisabled) return;
    setText("");
    void command.run();
  };
  const isComplete = () => text.trim().toLowerCase() === `/${found[at]!.slash}`;
  const complete = () => setText(`/${found[at]!.slash}`);
  /** Whether the text is a command, and no message. A part of its name is only completed,
   *  so that a slash and Enter do not clear the chat. */
  const runTyped = () => {
    if (found.length === 0) return false;
    if (isComplete()) run(found[at]);
    else complete();
    return true;
  };
  return {
    found,
    at,
    run,
    runTyped,
    /** Whether the key was for the list. */
    onKeyDown: (event: KeyboardEvent) => {
      if (found.length === 0 || event.shiftKey) return false;
      const { key } = event;
      if (key === "ArrowDown") setPicked((at + 1) % found.length);
      else if (key === "ArrowUp") setPicked((at + found.length - 1) % found.length);
      else if (key === "Escape") setClosedAt(text);
      else if (key === "Tab" && !isComplete()) complete();
      else if (key === "Enter") {
        // A key that is held down must not also run what it has completed.
        if (!event.repeat) runTyped();
      }
      else return false;
      event.preventDefault();
      event.stopPropagation();
      return true;
    },
    field: {
      "aria-autocomplete": "list" as const,
      "aria-haspopup": "listbox" as const,
      "aria-controls": found.length > 0 ? LIST : undefined,
      "aria-activedescendant": found.length > 0 ? `${LIST}-${at}` : undefined,
    },
  };
}

export function SlashList({ found, at, run }: ReturnType<typeof useSlash>) {
  if (found.length === 0) return null;
  return (
    <div className="slash" role="listbox" id={LIST} aria-label="Commands">
      {found.map((command, index) => (
        <div
          data-agent="caller"
          key={command.slash}
          id={`${LIST}-${index}`}
          role="option"
          aria-selected={index === at}
          aria-disabled={command.isDisabled ?? false}
          // The field keeps the cursor.
          onPointerDown={(event) => event.preventDefault()}
          onClick={() => run(command)}
        >
          <b>/{command.slash}</b> {command.title}
        </div>
      ))}
    </div>
  );
}
