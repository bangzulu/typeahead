// Kör testsviten (web/tests.txt) mot sökmotorn: node --test
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { PlaceIndex, decodeData } = require("../web/search.js");
const read = f => readFileSync(new URL(`../web/${f}`, import.meta.url), "utf8");
const index = new PlaceIndex(decodeData(...["places", "pois", "streets", "pois_tillval"].map(f => JSON.parse(read(`${f}.json`)))), JSON.parse(read("aliases.json")));

const lines = read("tests.txt").split("\n").filter(l => l.trim() && !l.startsWith("#"));
const cases = lines.filter(l => l.includes("=>")).map(l => l.split("=>").map(s => s.trim()));
const rankCases = lines.filter(l => l.includes("~>")).map(l => l.split("~>").map(s => s.trim()));
for (const [q, expected] of cases) {
  test(`${q} => ${expected}`, () => {
    const top = index.search(q, 8)[0];
    assert.equal(top?.name.toLowerCase(), expected.toLowerCase());
  });
}

test("placeringsfall går att köra (visar plats, räknas inte som fel)", () => {
  for (const [q, expected] of rankCases) {
    const rank = index.search(q, 20).findIndex(r => r.name.toLowerCase() === expected.toLowerCase()) + 1;
    console.log(`  ${q} ~> ${expected}: ${rank || "–"}`);
  }
});

test("svarstid under 50 ms per sökning", () => {
  for (const [q] of [...cases, ...rankCases]) {
    const t = performance.now();
    index.search(q, 8);
    assert.ok(performance.now() - t < 50, q);
  }
});

test("tillvalsplatser visas bara när de väljs", () => {
  assert.ok(!index.search("vanadis sushi", 8).some(r => r.extra));
  index.setOpts({ types: { extra: true } });
  const hit = index.search("vanadis sushi", 8).some(r => r.extra);
  index.setOpts({ types: { extra: false } });
  assert.ok(hit);
});

test("husnummer på en ifylld gata", () => {
  const st = index.search("ältavägen", 8).find(r => r.type === "street");
  const all = index.streetNumbers(st.id, "", 100), some = index.streetNumbers(st.id, "17", 100);
  assert.equal(all.length, st.weight);
  assert.ok(some.length && some.every(r => r.name.startsWith("Ältavägen 17") && r.street === st.id));
});
