// Platsuppslag v2 – hållplatser, POI och adresser (gata + husnummer).
// Index: sorterad array av (nyckel, platsindex) med binärsökning på prefix –
// klarar ~50 000 platser utan att bygga miljontals prefix-set.
const MAX_PREFIX = 25;
const NEAR_NUM = 30; // närmaste husnummer högst så här långt bort
const MODE_BONUS = { metro: 40, train: 40, tram: 20, ferry: 10, bus: 0 };
const TYPE_RANK = { stop: 0, poi: 1, street: 2, address: 2 };
const POP_SCALE = { stop: 200, poi: 120, street: 80 };
const DEFAULT_OPTS = { poiPenalty: 250, addressPenalty: 300, stopsFirst: "clean", types: { stop: true, poi: true, address: true, extra: false } };
const ALNUM = /[\p{L}\p{N}]/u;

function fold(s) {
  let out = "";
  for (const c of s) {
    const base = (c.toLowerCase()[0] || c).normalize("NFKD")[0];
    out += ALNUM.test(base) ? base : " ";
  }
  return out;
}
function lowerKeep(s) {
  let out = "";
  for (const c of s) {
    const lc = c.toLowerCase()[0] || c;
    out += ALNUM.test(lc) ? lc : " ";
  }
  return out;
}
function tokensWithPos(f) {
  const toks = [], re = /[^ ]+/g;
  let m;
  while ((m = re.exec(f))) toks.push([m[0], m.index]);
  return toks;
}
function maxEdits(n) { return n < 3 ? 0 : n <= 5 ? 1 : 2; }
function lev(a, b, k) {
  if (Math.abs(a.length - b.length) > k) return k + 1;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    let rowMin = i;
    for (let j = 1; j <= b.length; j++) {
      const v = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      cur.push(v);
      if (v < rowMin) rowMin = v;
    }
    if (rowMin > k) return k + 1;
    prev = cur;
  }
  return prev[b.length];
}
function prefixDistance(q, tok, k) {
  let best = null;
  for (const L of [q.length - 1, q.length, q.length + 1]) {
    if (L <= 0 || L > tok.length) continue;
    const d = lev(q, tok.slice(0, L), k);
    if (d <= k && (best === null || d < best)) best = d;
  }
  return best;
}
function haversineKm(lat1, lon1, lat2, lon2) {
  const r = Math.PI / 180, dp = (lat2 - lat1) * r, dl = (lon2 - lon1) * r;
  const a = Math.sin(dp / 2) ** 2 + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin(dl / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(a));
}
function makeVariant(text, isAlias, curated = false) {
  const f = fold(text), tokens = tokensWithPos(f);
  return { text, lowered: lowerKeep(text), tokens, joined: tokens.map(t => t[0]).join(""), isAlias, curated };
}
function autoAliases(name) {
  const out = [];
  if (name.includes("S:t ")) out.push(name.replace("S:t ", "St "), name.replace("S:t ", "Sankt "));
  if (name.includes("Sankt ")) out.push(name.replace("Sankt ", "S:t "), name.replace("Sankt ", "St "));
  return out;
}
const numKey = n => fold(n).replace(/ /g, "");
const numVal = n => parseInt(n, 10) || 0;

// Delar "storgatan 12b" / "storgatan 12 b" i gatudel + husnummer
function splitHouseNumber(qtoks) {
  const n = qtoks.length;
  if (n >= 2 && /^\d+[a-z]?$/.test(qtoks[n - 1])) return { street: qtoks.slice(0, n - 1), num: qtoks[n - 1] };
  if (n >= 3 && /^[a-z]$/.test(qtoks[n - 1]) && /^\d+$/.test(qtoks[n - 2])) return { street: qtoks.slice(0, n - 2), num: qtoks[n - 2] + qtoks[n - 1] };
  return null;
}

class PlaceIndex {
  constructor(records, aliases = {}, opts = {}) {
    this.opts = { ...DEFAULT_OPTS, ...opts, types: { ...DEFAULT_OPTS.types, ...(opts.types || {}) } };
    const al = {};
    for (const [k, v] of Object.entries(aliases)) if (!k.startsWith("_")) al[fold(k).trim()] = v;
    this.places = records.map(r => {
      const p = { modes: [], weight: 0, ...r, variants: [makeVariant(r.name, false)] };
      p.aliasNames = [...(al[fold(r.name).trim()] || []), ...(r.aliases || [])];
      if (p.type === "stop") {
        // egna alias (aliases.json, S:t/Sankt) räknas som namnet vid exakt träff, registrets synonymer gör det inte
        for (const a of [...autoAliases(r.name), ...(al[fold(r.name).trim()] || [])]) p.variants.push(makeVariant(a, true, true));
        for (const a of r.aliases || []) p.variants.push(makeVariant(a, true));
      }
      if (p.numbers) p.numbers = p.numbers.map(([n, lat, lon]) => [n, numKey(n), lat, lon]).sort((a, b) => numVal(a[0]) - numVal(b[0]) || a[1].localeCompare(b[1]));
      return p;
    });
    // nyckelarray för prefixsökning
    const entries = [], vocab = new Map();
    this.places.forEach((p, i) => {
      for (const v of p.variants) {
        const keys = new Set(v.tokens.map(t => t[0]));
        if (v.tokens.length > 1) keys.add(v.joined);
        for (const k of keys) entries.push([k.slice(0, MAX_PREFIX), i]);
        for (const [t] of v.tokens) { let s = vocab.get(t); if (!s) vocab.set(t, (s = [])); s.push(i); }
      }
    });
    entries.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
    this.keys = entries.map(e => e[0]);
    this.ids = Int32Array.from(entries, e => e[1]);
    this.vocabByFirst = new Map();
    for (const [t, ids] of vocab) {
      let b = this.vocabByFirst.get(t[0]); if (!b) this.vocabByFirst.set(t[0], (b = []));
      b.push([t, ids]);
    }
    this.maxLogW = {};
    for (const p of this.places) this.maxLogW[p.type] = Math.max(this.maxLogW[p.type] || 1, Math.log1p(p.rankWeight ?? p.weight));
    this.cache = new Map();
    // orter (ledtråd/kommun) för frågor som "Karolinska universitetssjukhuset Solna"
    this.orter = new Set();
    for (const p of this.places) for (const o of [p.hint, p.kommun]) if (o) this.orter.add(fold(o).trim());
    this.counts = this.places.reduce((c, p) => { const k = p.extra ? "extra" : p.type; c[k] = (c[k] || 0) + 1; return c; }, {});
  }

  setOpts(o) { this.opts = { ...this.opts, ...o, types: { ...this.opts.types, ...(o.types || {}) } }; }

  prefixIds(p) {
    p = p.slice(0, MAX_PREFIX);
    if (this.cache.has(p)) return this.cache.get(p);
    let lo = 0, hi = this.keys.length;
    while (lo < hi) { const m = (lo + hi) >> 1; if (this.keys[m] < p) lo = m + 1; else hi = m; }
    const s = new Set();
    for (let i = lo; i < this.keys.length && this.keys[i].startsWith(p); i++) s.add(this.ids[i]);
    if (this.cache.size > 400) this.cache.clear();
    this.cache.set(p, s);
    return s;
  }

  fuzzyPlaces(qt) {
    const k = maxEdits(qt.length), hits = new Set();
    if (!k) return hits;
    for (const [tok, ids] of this.vocabByFirst.get(qt[0]) || []) { // stavfel i första bokstaven fångas inte
      if (tok.length < qt.length - k) continue;
      if (prefixDistance(qt, tok, k) !== null) for (const i of ids) hits.add(i);
    }
    return hits;
  }

  candidates(qtoks) {
    const inter = sets => { const [first, ...rest] = [...sets].sort((a, b) => a.size - b.size); return new Set([...first].filter(x => rest.every(s => s.has(x)))); };
    const sets = qtoks.map(t => this.prefixIds(t));
    const c = inter(sets);
    if (qtoks.length > 1) for (const i of this.prefixIds(qtoks.join(""))) c.add(i);
    let stops = 0;
    for (const i of c) if (this.places[i].type === "stop" && ++stops >= 3) break;
    if (stops < 3 && qtoks.some(t => t.length >= 3)) {
      const fz = sets.map((s, j) => { const f = this.fuzzyPlaces(qtoks[j]); for (const i of s) f.add(i); return f; });
      for (const i of inter(fz)) c.add(i);
    }
    return c;
  }

  scoreVariant(v, qtoks, qlow) {
    const qjoined = qtoks.join(""), used = new Set(), matches = [];
    let edits = 0, fullTokens = 0, ok = true;
    qtoks.forEach((qt, qi) => {
      if (!ok) return;
      let found = null;
      for (let ti = 0; ti < v.tokens.length; ti++) {
        const [nt, pos] = v.tokens[ti];
        if (!used.has(ti) && nt.startsWith(qt)) { found = [ti, pos, qt.length, 0]; break; }
      }
      if (!found) {
        const k = maxEdits(qt.length);
        for (let ti = 0; ti < v.tokens.length && k; ti++) {
          if (used.has(ti)) continue;
          const [nt, pos] = v.tokens[ti], d = prefixDistance(qt, nt, k);
          if (d !== null && (!found || d < found[3])) found = [ti, pos, Math.min(qt.length, nt.length), d];
        }
      }
      if (!found) { ok = false; return; }
      used.add(found[0]); matches.push(found); edits += found[3];
      if (found[3] === 0 && v.tokens[found[0]][0] === qt) fullTokens++; // helt ord, även det sista
    });
    const qstr = qtoks.join(" "), nstr = v.tokens.map(t => t[0]).join(" ");
    let s, m = ok ? matches : [];
    if (nstr === qstr || v.joined === qjoined) s = 1000;
    else if (nstr.startsWith(qstr)) s = nstr[qstr.length] === " " ? 640 : 600; // helt första ord: Arlanda terminal 4 före Arlandagymnasiet
    else if (v.joined.startsWith(qjoined)) {
      s = 550;
      if (!ok) m = v.tokens.length ? [[0, v.tokens[0][1], qjoined.length, 0]] : [];
    } else if (ok) s = 300 + (matches.length && matches[0][0] === 0 ? 80 : 0);
    else return null;
    const parts = { match: s };
    let diac = 0;
    m.forEach(([, pos, , d], j) => {
      const ql = qlow[j];
      if (d || ql === undefined) return;
      const nl = v.lowered.slice(pos, pos + ql.length);
      if (nl === ql) diac += 15;
      else if (fold(ql) !== ql) diac -= 150;  // skrev å/ä/ö, namnet har a/o
      else diac -= 30;                         // skrev a/o, namnet har å/ä/ö (”lilla” ≠ Lillängen)
    });
    if (edits) parts.typo = -120 * edits;
    if (fullTokens) parts.words = 20 * fullTokens;
    if (diac) parts.diac = diac;
    if (v.isAlias) parts.alias = -30;
    s = Object.values(parts).reduce((a, b) => a + b, 0);
    return { s, hl: m.map(([, pos, ln]) => [pos, pos + ln]), edits, parts };
  }

  // poäng för en plats: textmatchning + popularitet + typavdrag (+ närhet)
  rank(qtoks, qlow, lat, lon, onlyStreets) {
    const o = this.opts;
    let cands = [...this.candidates(qtoks)];
    if (onlyStreets) cands = cands.filter(i => this.places[i].type === "street");
    cands = cands.filter(i => {
      const p = this.places[i];
      return p.extra ? o.types.extra === true : o.types[p.type === "street" ? "address" : p.type] !== false;
    });
    if (cands.length > 300 && qtoks.join("").length <= 2)
      cands = cands.sort((a, b) => TYPE_RANK[this.places[a].type] - TYPE_RANK[this.places[b].type] || (this.places[b].rankWeight ?? this.places[b].weight) - (this.places[a].rankWeight ?? this.places[a].weight)).slice(0, 300);
    const out = [];
    for (const i of cands) {
      const p = this.places[i];
      let best = null, nameHl = [], exact = false;
      for (const v of p.variants) {
        const r = this.scoreVariant(v, qtoks, qlow);
        if (r && !v.isAlias) nameHl = r.hl;
        if (r && (!v.isAlias || v.curated) && r.parts.match === 1000 && !r.edits) exact = true;
        if (r && (!best || r.s > best.r.s)) best = { r, v };
      }
      if (!best) continue;
      const parts = { ...best.r.parts };
      // popularitet inkl. samma station (fullt) och närliggande byten (1/4), se build_index.py
      parts.pop = (POP_SCALE[p.type] || 80) * Math.log1p(p.rankWeight ?? p.weight) / (this.maxLogW[p.type] || 1);
      // trafikslag: egna + samma station ger full bonus, närliggande byte halv
      if (p.type === "stop") parts.mode = Math.max(0, ...[...p.modes, ...(p.sameModes || [])].map(m => MODE_BONUS[m] || 0),
        ...(p.linkModes || []).map(m => (MODE_BONUS[m] || 0) / 2));
      if (p.type === "poi") parts.type = -o.poiPenalty;
      if (p.type === "street") parts.type = -o.addressPenalty;
      parts.len = -0.3 * p.name.length;
      let dist = null;
      if (lat != null && lon != null) { dist = haversineKm(lat, lon, p.lat, p.lon); parts.near = 150 * Math.exp(-dist / 2); }
      const score = Object.values(parts).reduce((a, b) => a + b, 0);
      out.push({ p, score, parts, hl: nameHl, alias: best.v.isAlias ? best.v.text : null, aliasHl: best.v.isAlias ? best.r.hl : [],
        typo: best.r.edits > 0, exact, dist });
    }
    return out;
  }

  toResult(x, extra = {}) {
    const p = x.p;
    return { id: p.id, type: p.type, extra: p.extra || undefined, name: p.name, hint: p.hint || null, kommun: p.kommun || null, cat: p.cat || null, modes: p.modes, sameModes: p.sameModes || [], linkModes: p.linkModes || [], links: p.links || [], rankWeight: p.rankWeight ?? p.weight, lat: p.lat, lon: p.lon,
      weight: p.weight, exact: x.exact || undefined, score: Math.round(x.score * 10) / 10, highlights: x.hl, matchedAlias: x.alias, aliasHighlights: x.aliasHl || [],
      aliases: p.aliasNames || [], typo: x.typo,
      distanceKm: x.dist, parts: x.parts, ...extra };
  }

  search(q, limit = 10, lat = null, lon = null) {
    const qtoks = tokensWithPos(fold(q)).map(t => t[0]);
    if (!qtoks.length) return [];
    const qlow = tokensWithPos(lowerKeep(q)).map(t => t[0]);
    const results = this.rank(qtoks, qlow, lat, lon, false).map(x => this.toResult(x));

    // sista ordet/orden är en ort: matcha resten mot namnet bland platser med den ledtråden eller kommunen
    for (let k = 1; k <= 2 && k < qtoks.length; k++) {
      const ort = qtoks.slice(-k).join(" ");
      if (!this.orter.has(ort)) continue;
      for (const x of this.rank(qtoks.slice(0, -k), qlow.slice(0, -k), lat, lon, false)) {
        const p = x.p;
        if (![p.hint, p.kommun].some(o => o && fold(o).trim() === ort)) continue;
        results.push(this.toResult(x, { score: Math.round((x.score - 20) * 10) / 10, parts: { ...x.parts, ort: -20 } }));
      }
    }

    // gata + husnummer -> adressträffar
    const hn = splitHouseNumber(qtoks);
    if (hn && this.opts.types.address !== false) {
      for (const x of this.rank(hn.street, qlow.slice(0, hn.street.length), lat, lon, true)) {
        const p = x.p, nums = p.numbers || [];
        const exact = nums.filter(n => n[1] === hn.num);
        // som Ruter/Entur: bara exakt husnummer, inga förslag på andra nummer som börjar likadant.
        // Finns bara bokstavsnummer (171A, 171B) visas de när man skrivit 171.
        let pick = exact.length ? exact.slice(0, 1) : nums.filter(n => /^\d+[a-zåäö]$/.test(n[1]) && n[1].slice(0, -1) === hn.num).slice(0, 3);
        // numret saknas i OSM: närmaste nummer på gatan, helst på samma sida (samma paritet)
        let near = false;
        if (!pick.length && !x.typo && /^\d+$/.test(hn.num)) {
          const want = numVal(hn.num), d = n => Math.abs(numVal(n[0]) - want) * 2 + (numVal(n[0]) % 2 !== want % 2 ? 1 : 0);
          const best = nums.filter(n => numVal(n[0]) && Math.abs(numVal(n[0]) - want) <= NEAR_NUM).sort((a, b) => d(a) - d(b))[0];
          if (best) { pick = [best]; near = true; }
        }
        // gatan finns men inte numret i OSM: visa gatan hellre än en felstavad gata med numret
        if (!pick.length && !x.typo) { results.push(this.toResult(x, { score: Math.round((x.score - 40) * 10) / 10, parts: { ...x.parts, num: -40 } })); continue; }
        for (const [disp, key, nlat, nlon] of pick) {
          const name = `${p.name} ${disp}`, start = p.name.length + 1, bonus = key === hn.num ? 60 : near ? 0 : 20;
          results.push(this.toResult(x, {
            id: `${p.id}:${key}`, type: "address", name, lat: nlat, lon: nlon, nearestNumber: near || undefined, exact: (!near && x.exact) || undefined,
            score: Math.round((x.score + bonus) * 10) / 10, parts: { ...x.parts, num: bonus },
            highlights: near ? x.hl : [...x.hl, [start, start + Math.min(disp.length, hn.num.length)]],
          }));
        }
      }
    }
    // samma plats från flera vägar (hela frågan, utan ort): behåll bästa poängen
    const byId = new Map();
    for (const r of results) { const o = byId.get(r.id); if (!o || r.score > o.score) byId.set(r.id, r); }
    const uniq = [...byId.values()];
    // Hållplatsföreträde: hållplatser som matchar utan stavfel sorteras före POI och adresser;
    // felstavade hållplatser konkurrerar på poäng med allt annat.
    // Exakt namnträff på hållplats (namnet eller eget alias, inga stavfel) går före andra hållplatser.
    const tier = r => r.type !== "stop" ? 1 : r.exact ? -1 : this.opts.stopsFirst === "all" || (this.opts.stopsFirst === "clean" && !r.typo) ? 0 : 1;
    uniq.sort(this.opts.stopsFirst === "none" ? (a, b) => b.score - a.score : (a, b) => tier(a) - tier(b) || b.score - a.score);
    return uniq.slice(0, limit);
  }
}

// Avkodar de kompakta datafilerna (places.json, pois.json, streets.json) till poster för PlaceIndex.
const MODE_BITS = [["metro", 1], ["train", 2], ["tram", 4], ["ferry", 8], ["bus", 16], ["other", 32]];
const bitsToModes = b => MODE_BITS.filter(([, x]) => b & x).map(([m]) => m);
function decodeData(places, pois = [], streets = [], extra = []) {
  const all = MODE_BITS.map(([m]) => m).filter(m => m !== "other");
  return [
    ...places.map((r, i) => {
      const p = { id: "s" + i, type: "stop", name: r[0], lat: r[1], lon: r[2], weight: r[3], modes: bitsToModes(r[4]),
        hint: r[5] || null, kommun: r[6] || null, rankWeight: r[8] ?? r[3], aliases: r[9] || [],
        links: (r[7] || []).map(([n, m, b, same]) => ({ name: n, meters: m, same: !!same, modes: bitsToModes(b) })) };
      const own = new Set(p.modes), other = all.filter(m => !own.has(m));
      p.sameModes = other.filter(m => p.links.some(l => l.same && l.modes.includes(m)));
      p.linkModes = other.filter(m => !p.sameModes.includes(m) && p.links.some(l => !l.same && l.modes.includes(m)));
      return p;
    }),
    ...pois.map((r, i) => ({ id: "p" + i, type: "poi", name: r[0], cat: r[1], lat: r[2], lon: r[3], hint: r[4] || null, weight: r[5] })),
    ...extra.map((r, i) => ({ id: "k" + i, type: "poi", extra: true, name: r[0], cat: r[1], lat: r[2], lon: r[3], hint: r[4] || null, weight: r[5] })),
    ...streets.map((r, i) => ({ id: "a" + i, type: "street", name: r[0], hint: r[1] || null, weight: r[2], lat: r[3], lon: r[4],
      numbers: r[5].map(([n, dl, dn]) => [n, r[3] + dl / 1e5, r[4] + dn / 1e5]) })),
  ];
}

if (typeof module !== "undefined") module.exports = { PlaceIndex, fold, decodeData };
