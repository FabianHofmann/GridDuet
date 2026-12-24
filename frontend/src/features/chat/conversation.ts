import type { ChatUpdate, Entry } from "../../core/generated";

export interface Conversation extends ChatUpdate {
  connected: boolean;
}

/** Put the new and changed entries of an update in their places. */
export function merge(old: Conversation | null, update: ChatUpdate): Conversation {
  const isSame = old?.conversation === update.conversation;
  const entries = new Map((isSame ? old.entries : []).map((entry) => [entry.id, entry]));
  for (const entry of update.entries) entries.set(entry.id, entry);
  return { ...update, entries: [...entries.values()], connected: true };
}

/** Steps that follow each other are shown as one. */
export function inBlocks(entries: Entry[]): Entry[][] {
  const blocks: Entry[][] = [];
  for (const entry of entries) {
    const last = blocks.at(-1);
    if (entry.kind === "step" && last?.[0]?.kind === "step") last.push(entry);
    else blocks.push([entry]);
  }
  return blocks;
}
