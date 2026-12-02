"""Första gallring av POI mot OSM-kvalitetsdata (poi_quality.tsv från poi_quality.py).

  python gallra_poi.py
    work/poi_quality.tsv + data/pois_all.json -> data/pois_kept.json, data/pois_gallrade.json (+ orsak), data/gallring.csv

Regler (en plats gallras om alla OSM-objekt bakom den träffas):
  1. Namnet säger att den är stängd/nedlagd.
  2. Livscykeltagg (disused:/was:/abandoned:/removed:).
  3. Namnet är bara kategorin ("Café", "Förskola", "Lekplats" …) – går inte att söka fram meningsfullt.
  4. Snabbrörlig verksamhet (restaurang, kafé, bar …) som inte ändrats/kontrollerats sedan 2020.
  5. Mellanrörlig verksamhet (butik, apotek, bank, vård, förskola …) som inte ändrats/kontrollerats sedan 2018.
  6. Aldrig redigerad (version 1) och äldre än 2019 – utom stabila kategorier (kyrkor, parker, naturreservat …).
"""
import csv
import json
import re
import sys
from collections import defaultdict

from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from paths import DATA, WORK  # noqa: E402
from textutil import fold, haversine_km  # noqa: E402

FAST = {"Restaurang", "Snabbmat", "Kafé", "Bar", "Pub", "Nattklubb", "Galleri", "Föreningslokal"}
MEDIUM = {"Matbutik", "Apotek", "Bank", "Post", "Tandvård", "Vård", "Vårdcentral", "Vandrarhem", "Biograf", "Förskola"}
STABLE = {"Naturreservat", "Kyrka", "Kyrka/samfund", "Slott", "Herrgård", "Monument", "Park", "Golfbana", "Museum",
          "Sevärdhet", "Utsiktsplats", "Arena", "Universitet", "Högskola", "Sjukhus", "Djurpark", "Nöjespark", "Strand", "Mässhall"}
GENERIC = {
    "Restaurang": {"restaurang", "grill", "pizzeria", "pizza", "sushi", "thai", "kebab", "lunchrestaurang"},
    "Snabbmat": {"grill", "kiosk", "gatukok", "pizzeria", "pizza", "sushi", "kebab", "korvkiosk", "snabbmat"},
    "Kafé": {"kafe", "cafe", "cafeteria", "kiosk", "fik", "kafeteria"},
    "Park": {"park", "lekplats", "lekpark", "parklek"},
    "Förskola": {"forskola", "dagis"}, "Skola": {"skola"}, "Bibliotek": {"bibliotek"}, "Apotek": {"apotek"},
    "Bensinstation": {"bensinstation", "mack"}, "Hotell": {"hotell"}, "Kyrka/samfund": {"kyrka", "kapell"},
    "Marina": {"marina", "brygga", "bryggan", "batplats", "gasthamn"}, "Bar": {"bar"}, "Pub": {"pub"},
    "Tandvård": {"tandlakare", "tandvard"}, "Sporthall": {"sporthall", "idrottshall", "gym"},
}
CLOSED = re.compile(r"\b(stängd|stängt|nedlagd|nedlagt|closed|ej i drift|upphört)\b", re.I)


def year(d):
    return int(d[:4]) if d and d[:4].isdigit() else 0


def reason(r):
    name, cat, ver, last, chk, life = r[2], r[3], int(r[4]), r[5], r[8], r[-1]
    fresh = max(year(last), year(chk))
    if CLOSED.search(name):
        return "namnet säger stängd/nedlagd"
    if life == "1" and cat not in STABLE:
        return "markerad som nedlagd i OSM (livscykeltagg)"
    if fold(name).strip() in GENERIC.get(cat, set()):
        return "namnet är bara kategorin"
    if cat in FAST and fresh < 2021:
        return f"snabbrörlig verksamhet, senast ändrad {fresh}"
    if cat in MEDIUM and fresh < 2019:
        return f"verksamhet ej ändrad sedan {fresh}"
    if ver == 1 and fresh < 2019 and cat not in STABLE:
        return f"aldrig redigerad sedan {fresh}"
    return None


def main(qfile, pois_file):
    rows = list(csv.reader(open(qfile, encoding="utf-8"), delimiter="\t"))[1:]
    idx = defaultdict(list)
    for r in rows:
        idx[(fold(r[2]).strip(), r[3])].append((float(r[6]), float(r[7]), reason(r), r))
    pois = json.load(open(pois_file, encoding="utf-8"))
    keep, gone, report = [], [], []
    for p in pois:
        name, cat, lat, lon = p[0], p[1], p[2], p[3]
        recs = [x for x in idx.get((fold(name).strip(), cat), []) if haversine_km(lat, lon, x[0], x[1]) < 0.35]
        if recs and all(x[2] for x in recs):
            freshest = max(recs, key=lambda x: (x[3][5], x[3][8]))
            why = freshest[2]
            gone.append(p + [why])
            r = freshest[3]
            report.append([name, cat, p[4], why, r[5], r[8], r[4], f"https://www.openstreetmap.org/{'node' if r[0] == 'n' else 'way'}/{r[1]}"])
        else:
            keep.append(p)
    w = lambda f, rs: open(f, "w", encoding="utf-8").write(
        "[\n" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in rs) + "\n]\n")
    w(DATA / "pois_kept.json", keep)
    w(DATA / "pois_gallrade.json", gone)
    with open(DATA / "gallring.csv", "w", encoding="utf-8", newline="") as f:
        cw = csv.writer(f)
        cw.writerow(["namn", "kategori", "ort", "orsak", "senast ändrad", "check_date", "version", "osm"])
        cw.writerows(sorted(report, key=lambda x: (x[3], x[1], x[0])))
    print(f"kvar {len(keep)}, gallrade {len(gone)}")
    from collections import Counter
    for k, v in Counter(re.sub(r"\d{4}", "ÅÅÅÅ", g[-1]) for g in gone).most_common():
        print(f"{v:5}  {k}")
    for k, v in Counter(g[1] for g in gone).most_common(12):
        print(f"   {k}: {v}")


if __name__ == "__main__":
    main(str(WORK / "poi_quality.tsv"), str(DATA / "pois_all.json"))
