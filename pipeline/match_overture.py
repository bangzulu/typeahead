"""Steg 3: matcha POI mot Overture Maps (work/overture_sthlm.tsv från overture_fetch.py).
Skriver data/overture_match.json för gallrade och data/overture_closed.json för kvarvarande POI som Overture säger är stängda."""
import csv, json, sys, re
from collections import defaultdict
from rapidfuzz import fuzz
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from paths import DATA, WORK
from textutil import fold, haversine_km

GEN = {"restaurang", "restaurant", "pizzeria", "cafe", "kafe", "ab", "hb", "bar", "pub", "grill", "sushi", "och", "the", "i", "pa", "stockholm"}
def norm(s): return " ".join(t for t in fold(s).split() if t not in GEN)
def similar(a, b):
    na, nb = norm(a), norm(b)
    if not na or not nb: return fuzz.ratio(fold(a), fold(b)) >= 90
    return fuzz.token_set_ratio(na, nb) >= 88 or (len(na) >= 4 and (na in nb or nb in na))

ov = []
for r in csv.DictReader(open(sys.argv[1] if len(sys.argv) > 1 else WORK / "overture_sthlm.tsv", encoding="utf-8"), delimiter="\t"):
    ov.append((r["name"], float(r["lat"]), float(r["lon"]), float(r["confidence"] or 0), r["status"], r["datasets"], r["updated"]))
CELL = 0.001
grid = defaultdict(list)
for o in ov: grid[(int(o[1] / CELL), int(o[2] / CELL))].append(o)

def best(name, lat, lon, maxd=75):
    out = None
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            for o in grid.get((int(lat / CELL) + di, int(lon / CELL) + dj), ()):
                d = haversine_km(lat, lon, o[1], o[2]) * 1000
                if d <= maxd and similar(name, o[0]):
                    cand = (o[4] != "permanently_closed", o[3], -d, o)
                    if out is None or cand > out[0]: out = (cand, round(d))
    return None if out is None else {"name": out[0][3][0], "dist": out[1], "confidence": round(out[0][3][3], 2),
                                     "status": out[0][3][4] or "okänd", "datasets": out[0][3][5], "updated": out[0][3][6]}

gone = json.load(open(DATA / "pois_gallrade.json", encoding="utf-8"))
m = {}
for g in gone:
    b = best(g[0], g[2], g[3])
    if b: m[f"{g[0]}|{g[2]}|{g[3]}"] = b
json.dump(m, open(DATA / "overture_match_all.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
from collections import Counter
print("gallrade:", len(gone), "matchade i Overture:", len(m), Counter(v["status"] for v in m.values()))
print("  varav öppna/okänd med confidence>=0.7:", sum(1 for v in m.values() if v["status"] != "permanently_closed" and v["confidence"] >= 0.7))

kept = json.load(open(DATA / "pois_kept.json", encoding="utf-8"))
closed = {}
for p in kept:
    b = best(p[0], p[2], p[3])
    if b and b["status"] == "permanently_closed":
        closed[f"{p[0]}|{p[2]}|{p[3]}"] = b
json.dump(closed, open(DATA / "overture_closed.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print("kvarvarande POI som Overture säger är permanent stängda:", len(closed), "av", len(kept),
      "| matchade alls:", "—")
