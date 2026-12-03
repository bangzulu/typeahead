// Platsuppslag – server utan beroenden: typeahead-API + testbänken (web/).
//
//   node server.mjs            -> http://localhost:8080
//   GET /api/places?q=skärh&limit=8&types=stop,poi,address[,extra]   (extra = POI utanför grundurvalet, av som standard)
//       valfritt: poi_penalty, address_penalty (justera typavdrag), debug=1 (alla fält inkl. poängfördelning)
//   GET /api/health
import http from "node:http";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { PlaceIndex, decodeData } = require("./web/search.js");

const WEB = join(fileURLToPath(new URL(".", import.meta.url)), "web");
const PORT = Number(process.env.PORT) || 8080;
const TYPES = new Set(["stop", "poi", "address", "extra"]);
const MIME = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
  ".txt": "text/plain; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon" };

const readJson = async f => JSON.parse(await readFile(join(WEB, f), "utf8"));
const t0 = performance.now();
const [places, pois, streets, extra, aliases] = await Promise.all(
  ["places.json", "pois.json", "streets.json", "pois_tillval.json", "aliases.json"].map(f => readJson(f).catch(() => (f === "aliases.json" ? {} : []))));
const index = new PlaceIndex(decodeData(places, pois, streets, extra), aliases);
const meta = await readJson("meta.json").catch(() => ({}));
const DEFAULTS = { poiPenalty: index.opts.poiPenalty, addressPenalty: index.opts.addressPenalty, types: { stop: true, poi: true, address: true, extra: false } };
console.log(`Index: ${JSON.stringify(index.counts)} på ${Math.round(performance.now() - t0)} ms`);

// Ortledtråd som i gränssnittet: hållplatser visar kommun (+ närmaste station om namnet finns flera gånger i kommunen)
const hintOf = r => r.type === "stop"
  ? (r.kommun ? r.kommun + (r.hint && r.hint !== r.kommun ? ", vid " + r.hint : "") : r.hint)
  : r.hint;

function places_(url) {
  const q = (url.searchParams.get("q") || "").slice(0, 100);
  const limit = Math.min(Math.max(parseInt(url.searchParams.get("limit") || "8", 10) || 8, 1), 50);
  const types = (url.searchParams.get("types") || "").split(",").filter(t => TYPES.has(t));
  const num = (k, d) => { const v = Number(url.searchParams.get(k)); return url.searchParams.has(k) && Number.isFinite(v) ? Math.min(Math.max(v, 0), 2000) : d; };
  const opts = {
    poiPenalty: num("poi_penalty", DEFAULTS.poiPenalty), addressPenalty: num("address_penalty", DEFAULTS.addressPenalty),
    types: types.length ? { stop: types.includes("stop"), poi: types.includes("poi"), address: types.includes("address"), extra: types.includes("extra") } : DEFAULTS.types,
  };
  const debug = url.searchParams.get("debug") === "1";
  const t = performance.now();
  index.setOpts(opts);           // sökningen är synkron, så inställningarna kan inte blandas mellan anrop
  // street=<id>: husnummer på en vald gata (gränssnittets "fyll i gatan"); q:s sista ord är nummerprefix
  const street = url.searchParams.get("street");
  const res = street ? index.streetNumbers(street, (q.match(/(\d+\s*[a-zåäö]?)\s*$/i) || ["", ""])[1], limit) : index.search(q, limit);
  index.setOpts(DEFAULTS);
  const took_ms = Math.round((performance.now() - t) * 100) / 100;
  if (debug) return { query: q, took_ms, results: res };   // samma fält som sökmotorn ger testbänken
  return {
    query: q,
    took_ms,
    results: res.map(r => ({
      id: r.id, type: r.type === "street" ? "address" : r.type, name: r.name, hint: hintOf(r) || null,
      category: r.cat || undefined, extra: r.extra || undefined, modes: r.type === "stop" ? [...r.modes, ...r.sameModes] : undefined,
      nearbyModes: r.type === "stop" && r.linkModes.length ? r.linkModes : undefined,
      alias: r.matchedAlias || undefined, street: r.type === "street" ? r.id : r.street || undefined,
      lat: r.lat, lon: r.lon, score: r.score, typo: r.typo || undefined,
    })),
  };
}

const send = (res, status, body, type = MIME[".json"], extra = {}) => {
  res.writeHead(status, { "content-type": type, ...extra });
  res.end(body);
};

http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://x");
  try {
    if (url.pathname === "/api/places") {
      return send(res, 200, JSON.stringify(places_(url)), MIME[".json"], { "access-control-allow-origin": "*", "cache-control": "no-store" });
    }
    if (url.pathname === "/api/health") return send(res, 200, JSON.stringify({ ok: true, ...index.counts, ...meta }),
      MIME[".json"], { "access-control-allow-origin": "*", "cache-control": "no-store" });
    const rel = normalize(decodeURIComponent(url.pathname)).replace(/^([/\\])+/, "") || "index.html";
    if (rel.startsWith("..")) return send(res, 400, "bad path", "text/plain");
    const body = await readFile(join(WEB, rel));
    send(res, 200, body, MIME[extname(rel)] || "application/octet-stream",
      { "cache-control": rel.endsWith(".json") ? "public, max-age=3600" : "public, max-age=300" });
  } catch (e) {
    if (e.code === "ENOENT" || e.code === "EISDIR") return send(res, 404, "not found", "text/plain");
    console.error(e);
    send(res, 500, "error", "text/plain");
  }
}).listen(PORT, () => console.log(`Lyssnar på http://localhost:${PORT}`));
