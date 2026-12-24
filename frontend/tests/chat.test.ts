import assert from "node:assert/strict";
import { test } from "node:test";
import type { ChatUpdate, Entry } from "../src/core/generated.ts";
import { inBlocks, merge } from "../src/features/chat/conversation.ts";

const entry = (id: number, kind: Entry["kind"], text = ""): Entry => ({
  id,
  kind,
  text,
  status: null,
  needs_sign_in: false,
});
const update = (conversation: number, ...entries: Entry[]): ChatUpdate => ({
  conversation,
  working: false,
  status: null,
  entries,
});

test("an update replaces the entries that it holds and adds new ones", () => {
  const first = merge(null, update(1, entry(1, "human"), entry(2, "agent", "One")));
  const second = merge(first, update(1, entry(2, "agent", "One two"), entry(3, "step")));
  assert.deepEqual(
    second.entries.map(({ id, text }) => [id, text]),
    [
      [1, ""],
      [2, "One two"],
      [3, ""],
    ],
  );
  assert.deepEqual(merge(second, update(2)).entries, []);
});

test("steps in a row are one block", () => {
  const kinds = ["human", "step", "step", "agent", "step"] as const;
  const blocks = inBlocks(kinds.map((kind, id) => entry(id, kind)));
  assert.deepEqual(blocks.map((block) => block.length), [1, 2, 1, 1]);
});
