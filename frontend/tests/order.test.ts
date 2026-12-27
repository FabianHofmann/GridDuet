import assert from "node:assert/strict";
import { test } from "node:test";
import { inOrder } from "../src/core/order.ts";

const after = (ms: number) => new Promise((done) => setTimeout(done, ms));

test("a quick one waits for a slow one before it", async () => {
  const queue = inOrder();
  const log: string[] = [];
  const slow = queue(async () => {
    log.push("slow starts");
    await after(20);
    log.push("slow ends");
    return 1;
  });
  const quick = queue(async () => {
    log.push("quick");
    return 2;
  });
  assert.deepEqual(await Promise.all([slow, quick]), [1, 2]);
  assert.deepEqual(log, ["slow starts", "slow ends", "quick"]);
});

test("one that fails tells only who asked for it", async () => {
  const queue = inOrder();
  const failing = queue(() => Promise.reject(new Error("no")));
  const next = queue(() => Promise.resolve("done"));
  await assert.rejects(failing, /no/);
  assert.equal(await next, "done");
});
