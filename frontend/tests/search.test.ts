import assert from "node:assert/strict";
import { test } from "node:test";
import { fit, search } from "../src/core/search.ts";

test("each word has to be there, in any order", () => {
  assert.ok(fit("components prepare", "Prepare: Components") > 0);
  assert.equal(fit("components analyze", "Prepare: Components"), 0);
});

test("the start of a name comes first, then the start of a word", () => {
  const names = ["Seaport", "New port", "Portugal", "Port"];
  const { found, best } = search("port", names, (name) => name, 3);
  assert.deepEqual(found, ["Port", "Portugal", "New port"]);
  assert.equal(best, 5);
  assert.equal(search("x", names, (name) => name, 3).best, 0);
});

test("a short name comes before a longer one", () => {
  assert.ok(fit("hamb", "Hamburg") > fit("hamb", "Hamburg storage"));
});

test("a later start of a word counts", () => {
  assert.ok(fit("load", "overload load") > fit("load", "overloaded xy"));
  assert.ok(fit("ö", "Köln öst") > fit("ö", "Köln"));
});
