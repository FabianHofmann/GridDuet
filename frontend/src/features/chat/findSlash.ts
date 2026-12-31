import type { Command } from "../../core/commands";

/** The commands that a message can still become. With more words, it is one for the agent. */
export function findSlash(text: string, commands: Command[]): Command[] {
  const typed = /^\/([a-z]*)\s*$/i.exec(text)?.[1]?.toLowerCase();
  if (typed === undefined) return [];
  return commands
    .filter(({ slash }) => slash?.startsWith(typed))
    .sort((one, other) => one.slash!.localeCompare(other.slash!));
}
