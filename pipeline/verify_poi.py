"""Räddar gallrade POI som har stöd från andra källor och skriver ut slutfilerna.

Indata:  data/pois_kept.json + data/pois_gallrade.json (från gallra_poi.py), work/poi_quality.tsv,
         data/narhet_by_key.json (steg 1), data/overture_match_all.json (steg 3, valfri),
         data/skolverket_match.json (steg 4, valfri)
Utdata:  web/pois.json (besöksmål), web/pois_kommersiella.json (restauranger, butiker m.m.),
         data/pois_gallrade_kvar.json, data/poi_review.csv

Räddningsregler (inte för "hårda" orsaker: stängd/nedlagd i namnet, livscykeltagg, bara kategorinamn):
  1. Närhet: minst 2 andra verksamheter inom 30 m ändrade i OSM sedan 2023 – SVAGT, räddar inte ensamt
     (i täta stadsdelar är nästan allt "nära" något nyligen ändrat).
  2. Berikning: wikidata-länk, eller webbplats + (öppettider eller telefon).
  3. Overture: samma plats finns i Overture Maps (namnlikhet, inom 75 m), confidence >= 0.7 och antingen
     status open eller källa utöver BrightQuery (företagsregister lever kvar efter nedläggning).
  Veto: Overture säger permanently_closed eller Skolverket säger upphört -> räddas aldrig.
  4. Skolverket: förskola/skola finns som aktiv skolenhet (namnlikhet, inom 300 m).
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from paths import DATA as D, WEB as W, WORK  # noqa: E402
from textutil import fold, haversine_km  # noqa: E402

HARD = ("stängd", "nedlagd", "bara kategorin")


def load(p, default):
    p = D / p
    return json.load(open(p, encoding="utf-8")) if p.exists() else default


def main():
    gone = json.load(open(D / "pois_gallrade.json", encoding="utf-8"))
    pois = json.load(open(D / "pois_kept.json", encoding="utf-8"))
    rows = list(csv.reader(open(WORK / "poi_quality.tsv", encoding="utf-8"), delimiter="\t"))[1:]
    idx = defaultdict(list)
    for r in rows:
        idx[(fold(r[2]).strip(), r[3])].append(r)
    nh = load("narhet_by_key.json", {})
    ov = load("overture_match_all.json", {})
    sk = load("skolverket_match.json", {})

    kept_gone, rescued, review = [], [], []
    for g in gone:
        key = f"{g[0]}|{g[2]}|{g[3]}"
        rs = [r for r in idx[(fold(g[0]).strip(), g[1])] if haversine_km(g[2], g[3], float(r[6]), float(r[7])) < 0.35]
        r = max(rs, key=lambda r: r[5]) if rs else None
        ev, weak, veto = [], [], []
        hard = any(h in g[6] for h in HARD)
        o, s_ = ov.get(key), sk.get(key)
        if o and o["status"] == "permanently_closed":
            veto.append(f"Overture: permanent stängd (”{o['name']}”, {o['datasets']})")
        if s_ and s_["status"] == "UPPHORT":
            veto.append(f"Skolverket: upphört (”{s_['name']}”)")
        if r and not hard:
            if nh.get(key, {}).get("recent_shop", 0) >= 2:
                weak.append(f"närhet: {nh[key]['recent_shop']} verksamheter inom 30 m ändrade sedan 2023")
            if r[10] == "1" or (r[11] == "1" and (r[12] == "1" or r[14] == "1")):
                ev.append("berikad i OSM: " + ", ".join(n for n, c in (("wikidata", 10), ("webbplats", 11), ("öppettider", 12), ("telefon", 14)) if r[c] == "1"))
        if not hard and o and o["status"] != "permanently_closed" and o["confidence"] >= 0.7 and (
                o["status"] == "open" or o["datasets"] not in ("", "BrightQuery")):
            ev.append(f"Overture: ”{o['name']}” {o['dist']} m, {o['status']}, conf {o['confidence']}, {o['datasets']}, {o['updated']}")
        if not hard and s_ and s_["status"] in ("AKTIV", "VILANDE", "PLANERAD"):
            ev.append(f"Skolverket: ”{s_['name']}” ({s_['status']}) {s_['dist']} m")
        if veto:
            ev = []
        if ev:
            rescued.append(g[:6])
        else:
            kept_gone.append(g)
        osm = f"https://www.openstreetmap.org/{'node' if r[0] == 'n' else 'way'}/{r[1]}" if r else ""
        review.append([g[0], g[1], g[4], g[6], "räddad" if ev else "gallrad", " | ".join(ev), " | ".join(veto), " | ".join(weak), r[5] if r else "", osm])

    out = lambda f, rs: open(f, "w", encoding="utf-8").write(
        "[\n" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in rs) + "\n]\n")
    from build_osm import COMMERCIAL
    allp = pois + rescued
    out(W / "pois.json", [p for p in allp if p[1] not in COMMERCIAL])
    out(W / "pois_kommersiella.json", [p for p in allp if p[1] in COMMERCIAL])
    out(D / "pois_gallrade_kvar.json", kept_gone)
    with open(D / "poi_review.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["namn", "kategori", "ort", "gallringsorsak", "status", "stöd (räddar)", "emot (veto)", "svagt stöd (räddar inte ensamt)", "senast ändrad i OSM", "osm"])
        w.writerows(sorted(review, key=lambda x: (x[4], x[1], x[0])))
    print(f"räddade {len(rescued)}, fortfarande gallrade {len(kept_gone)}")
    from collections import Counter
    c = Counter()
    for x in review:
        for e in x[5].split(" | "):
            if e:
                c[e.split(":")[0]] += 1
    print(dict(c))


if __name__ == "__main__":
    main()
