import { useEffect, useLayoutEffect, useRef } from "react";

/** The order in which the command palette lists them. */
export const SECTIONS = ["Go to", "Network", "View", "Add"] as const;

/** Something to do from the command palette, and with keys if it has some. */
export interface Command {
  title: string;
  section: (typeof SECTIONS)[number];
  /** Such as `Mod+Shift+Z`, see `keys.ts`. The palette shows the first one. */
  keys?: string[];
  /** Other words to find it by. */
  words?: string;
  /** After a slash, this runs it in the chat. */
  slash?: string;
  /** Its keys do not work in a field, where they mean something else. */
  notInFields?: boolean;
  /** Runs again and again while its keys are held down. */
  repeats?: boolean;
  isDisabled?: boolean;
  /** Its keys mean this, and not the command of the network, while its panel is open. */
  isFirst?: boolean;
  run: () => unknown;
}

const registered = new Map<object, () => Command[]>();

/** All commands of what is on the page now. Those that take the keys of others come first. */
export const allCommands = (): Command[] => {
  const all = [...registered.values()].flatMap((read) => read());
  return [...all.filter(({ isFirst }) => isFirst), ...all.filter(({ isFirst }) => !isFirst)];
};

/**
 * Offer commands for as long as this component is there. The line above says in a comment
 * `// data-agent: …` how the agent does the same.
 */
export function useCommands(commands: Command[]) {
  const latest = useRef(commands);
  useLayoutEffect(() => {
    latest.current = commands;
  });
  useEffect(() => {
    const owner = {};
    registered.set(owner, () => latest.current);
    return () => void registered.delete(owner);
  }, []);
}
