import type { Command } from "../../core/commands";

/** What cannot be undone comes last, so that nobody runs it in a hurry. */
const rank = ({ slash }: Command) => (slash === "clear" ? 1 : 0);

/** The commands that a message can still become. With more words, it is one for the agent. */
export function findSlash(text: string, commands: Command[]): Command[] {
  const typed = /^\/([a-z]*)\s*$/i.exec(text)?.[1]?.toLowerCase();
  if (typed === undefined) return [];
  return commands
    .filter(({ slash }) => slash?.startsWith(typed))
    .sort((one, other) => rank(one) - rank(other) || one.slash!.localeCompare(other.slash!));
}
