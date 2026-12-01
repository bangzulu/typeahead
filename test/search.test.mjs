// Kör testsviten (web/tests.txt) mot sökmotorn: node --test
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { PlaceIndex, decodeData } = require("../web/search.js");
const read = f => readFileSync(new URL(`../web/${f}`, import.meta.url), "utf8");
const index = new PlaceIndex(decodeData(...["places", "pois", "streets", "pois_kommersiella"].map(f => JSON.parse(read(`${f}.json`)))), JSON.parse(read("aliases.json")));

const cases = read("tests.txt").split("\n").filter(l => l.trim() && !l.startsWith("#")).map(l => l.split("=>").map(s => s.trim()));
for (const [q, expected] of cases) {
  test(`${q} => ${expected}`, () => {
    const top = index.search(q, 8)[0];
    assert.equal(top?.name.toLowerCase(), expected.toLowerCase());
  });
}

test("svarstid under 50 ms per sökning", () => {
  for (const [q] of cases) {
    const t = performance.now();
    index.search(q, 8);
    assert.ok(performance.now() - t < 50, q);
  }
});

test("kommersiella platser visas bara när de väljs", () => {
  assert.ok(!index.search("vanadis sushi", 8).some(r => r.commercial));
  index.setOpts({ types: { commercial: true } });
  const hit = index.search("vanadis sushi", 8).some(r => r.commercial);
  index.setOpts({ types: { commercial: false } });
  assert.ok(hit);
});
