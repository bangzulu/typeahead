"""Kommungränser (admin_level=7) ur Geofabrik-PBF -> kommuner.geojson (förenklade)."""
import json
import sys

import osmium
from shapely.geometry import LineString, mapping
from shapely.ops import polygonize, unary_union

from paths import PBF as _PBF, WORK, DATA
PBF = sys.argv[1] if len(sys.argv) > 1 else str(_PBF)


class Rels(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.k = {}  # rel-id -> (namn, set(way-id))

    def relation(self, r):
        t = r.tags
        if t.get("boundary") == "administrative" and t.get("admin_level") == "7" and "name" in t:
            self.k[r.id] = (t["name"], {m.ref for m in r.members if m.type == "w"})


R = Rels()
R.apply_file(PBF)
need = set().union(*(w for _, w in R.k.values()))
print(len(R.k), "kommuner,", len(need), "gränsvägar", flush=True)


class Ways(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.lines = {}

    def way(self, w):
        if w.id in need:
            self.lines[w.id] = [(n.lon, n.lat) for n in w.nodes if n.location.valid()]


W = Ways()
W.apply_file(PBF, locations=True, idx="sparse_file_array," + str(WORK / "nodes_k.idx"))
feats = []
for name, ws in R.k.values():
    ls = [LineString(W.lines[w]) for w in ws if w in W.lines and len(W.lines[w]) >= 2]
    polys = list(polygonize(unary_union(ls)))
    if not polys:
        continue
    g = unary_union(polys)
    c = g.representative_point()
    if not (58.6 <= c.y <= 60.4 and 16.9 <= c.x <= 19.8):
        continue
    feats.append({"type": "Feature", "properties": {"name": name}, "geometry": mapping(g.simplify(0.0005))})
json.dump({"type": "FeatureCollection", "features": feats}, open(DATA / "kommuner.geojson", "w"), ensure_ascii=False)
print(len(feats), "kommuner i/nära länet:", sorted(f["properties"]["name"] for f in feats))
