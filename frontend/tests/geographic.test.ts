import assert from "node:assert/strict";
import { test } from "node:test";
import { geographic, isMapped } from "../src/features/schematic/geographic.ts";

const bus = (id: string, x: number, y: number) => ({
  id,
  x,
  y,
  // One of them is a composite that is open.
  width: id === "7" ? 600 : 190,
  height: 34 + (Number(id) % 5) * 26,
});

test("no two buses overlap, even where they are crowded", () => {
  const buses = Array.from({ length: 500 }, (_, i) =>
    bus(`${i}`, 7 + Math.sin(i) * (i % 3), 51 + Math.cos(i * 1.3) * (i % 3)),
  );
  const at = geographic(buses);
  assert.equal(Object.keys(at).length, 500);
  for (const a of buses)
    for (const b of buses) {
      if (a === b) continue;
      const [p, q] = [at[a.id]!, at[b.id]!];
      const apart =
        p.x + a.width <= q.x ||
        q.x + b.width <= p.x ||
        p.y + a.height <= q.y ||
        q.y + b.height <= p.y;
      assert.ok(apart, `${a.id} and ${b.id} overlap`);
    }
});

test("north is up and east is right", () => {
  const at = geographic([bus("0", 7, 47), bus("1", 14, 54), bus("2", 7, 54), bus("3", 14, 47)]);
  assert.ok(at["1"]!.y < at["3"]!.y);
  assert.ok(at["1"]!.x > at["2"]!.x);
});

test("buses without coordinates are not arranged like a map", () => {
  assert.ok(!isMapped([0, 1, 2, 3].map((i) => bus(`${i}`, 0, 0))));
  assert.ok(isMapped([0, 1, 2, 3].map((i) => bus(`${i}`, i, 0))));
});
