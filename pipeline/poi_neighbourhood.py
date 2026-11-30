"""Steg 1: aktivitet i närheten av gallrade POI.
För varje gallrad plats: hur många andra taggade OSM-objekt inom 30 m har ändrats sedan 2023?

  python poi_neighbourhood.py   (work/sweden.pbf + data/pois_gallrade.json -> data/narhet_by_key.json)
"""
import json
import math
import sys
from collections import defaultdict

import osmium
from paths import DATA, PBF, WORK

R_M = 30
gone = json.load(open(DATA / "pois_gallrade.json", encoding="utf-8"))
CELL = 0.0005  # ~55 m lat
grid = defaultdict(list)
for i, g in enumerate(gone):
    grid[(int(g[2] / CELL), int(g[3] / CELL))].append(i)
stats = [{"recent": 0, "recent_shop": 0, "total": 0, "newest": ""} for _ in gone]
coslat = math.cos(math.radians(59.4))


def near(lat, lon):
    ci, cj = int(lat / CELL), int(lon / CELL)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            for i in grid.get((ci + di, cj + dj), ()):
                g = gone[i]
                dy = (lat - g[2]) * 111_320
                dx = (lon - g[3]) * 111_320 * coslat
                if dx * dx + dy * dy <= R_M * R_M:
                    yield i


class H(osmium.SimpleHandler):
    def hit(self, o, lat, lon):
        name = o.tags.get("name")
        ts = o.timestamp.strftime("%Y-%m-%d")
        busy = any(k in o.tags for k in ("shop", "amenity", "office", "craft", "healthcare", "leisure", "tourism"))
        for i in near(lat, lon):
            if name and name == gone[i][0]:
                continue  # platsen själv
            s = stats[i]
            s["total"] += 1
            if ts >= "2023":
                s["recent"] += 1
                if busy:
                    s["recent_shop"] += 1
            s["newest"] = max(s["newest"], ts)

    def node(self, n):
        if len(n.tags) and n.location.valid() and 58.6 < n.location.lat < 60.4 and 16.9 < n.location.lon < 19.8:
            self.hit(n, n.location.lat, n.location.lon)

    def way(self, w):
        if not len(w.tags):
            return
        pts = [(nd.lat, nd.lon) for nd in w.nodes if nd.location.valid()]
        if not pts:
            return
        lat, lon = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        if 58.6 < lat < 60.4 and 16.9 < lon < 19.8:
            self.hit(w, lat, lon)


H().apply_file(str(PBF), locations=True, idx="sparse_file_array," + str(WORK / "nodes_n.idx"))
json.dump({f"{g[0]}|{g[2]}|{g[3]}": st for g, st in zip(gone, stats)}, open(DATA / "narhet_by_key.json", "w", encoding="utf-8"), ensure_ascii=False)
print("klart", sum(1 for s in stats if s["recent"]), "av", len(stats), "har ändringar inom 30 m sedan 2023")
