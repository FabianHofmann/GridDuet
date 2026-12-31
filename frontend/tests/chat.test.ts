import assert from "node:assert/strict";
import { test } from "node:test";
import type { ChatUpdate, Entry } from "../src/core/generated.ts";
import type { Command } from "../src/core/commands.ts";
import { describeContext } from "../src/features/chat/context.ts";
import { findSlash } from "../src/features/chat/findSlash.ts";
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

test("the line about the context says only what was counted", () => {
  const known = describeContext({ tokens: 41_203, limit: 200_000, shortened: false });
  assert.equal(known.text, "41,203 of 200K tokens");
  assert.equal(known.isNearLimit, false);
  assert.match(describeContext({ tokens: 170_000, limit: 200_000, shortened: false }).text, /compact/);
  const noLimit = describeContext({ tokens: 41_203, limit: null, shortened: false });
  assert.deepEqual([noLimit.text, noLimit.share], ["41,203 tokens", null]);
  assert.match(describeContext({ tokens: null, limit: 1_000_000, shortened: false }).text, /does not tell/);
  assert.match(describeContext({ tokens: null, limit: 1_000_000, shortened: true }).text, /next answer/);
});

test("a slash finds commands, and more words are a message", () => {
  const commands = ["optimize", "compact", "clear", undefined].map((slash): Command => ({ title: "", section: "View", slash, run: () => {} }));
  const names = (text: string) => findSlash(text, commands).map(({ slash }) => slash);
  assert.deepEqual(names("/"), ["clear", "compact", "optimize"]);
  assert.deepEqual(names("/C"), ["clear", "compact"]);
  assert.deepEqual(names("/clear "), ["clear"]);
  for (const text of ["", "clear", "/optimize only May", "/path/to", " /clear", "/x"]) assert.deepEqual(names(text), []);
});
