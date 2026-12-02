"""Plockar ut adresser och POI i Stockholms län ur en Geofabrik-PBF (sweden-latest.osm.pbf).

  python extract_osm.py            -> work/adr.tsv, work/poi.tsv

Utdata har samma format som Overpass-CSV, så build_osm.py kan läsa dem.
Länsgränsen tas från relationen med ISO3166-2=SE-AB i samma fil.
"""
import sys
import time
from array import array  # noqa: F401

import osmium
from shapely.geometry import LineString, Point
from shapely.ops import polygonize, unary_union
from shapely.prepared import prep

from paths import PBF as _PBF, WORK
PBF = sys.argv[1] if len(sys.argv) > 1 else str(_PBF)
IDX = sys.argv[2] if len(sys.argv) > 2 else str(WORK / "nodes.idx")
BB = (58.6, 16.9, 60.4, 19.8)  # grov box runt länet
LEIS = {"park", "stadium", "sports_centre", "swimming_pool", "nature_reserve", "ice_rink", "golf_course", "marina"}
SHOP = {"mall", "supermarket", "department_store"}
HIST = {"castle", "monument", "church", "manor"}
POI_COLS = ["name", "amenity", "shop", "tourism", "leisure", "healthcare", "historic", "natural", "office", "sport", "addr:city"]
ADR_COLS = ["addr:street", "addr:housenumber", "addr:postcode", "addr:city"]


def in_bb(lat, lon):
    return BB[0] <= lat <= BB[2] and BB[1] <= lon <= BB[3]


def is_addr(t):
    return "addr:street" in t and "addr:housenumber" in t


def is_poi(t):
    if "name" not in t:
        return False
    return ("amenity" in t or "tourism" in t or "healthcare" in t or t.get("leisure") in LEIS
            or t.get("shop") in SHOP or t.get("historic") in HIST
            or t.get("natural") == "beach" or t.get("office") == "government" or t.get("sport") == "swimming")


def clean(v):
    return (v or "").replace("\t", " ").replace("\n", " ").strip()


class Rels(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.county, self.rels, self.need = set(), [], set()

    def relation(self, r):
        t = r.tags
        if t.get("ISO3166-2") == "SE-AB" and t.get("boundary") == "administrative":
            self.county = {m.ref for m in r.members if m.type == "w"}
            print("län-relation", r.id, len(self.county), "vägar", flush=True)
        if is_addr(t) or is_poi(t):
            ws = [m.ref for m in r.members if m.type == "w" and m.role in ("outer", "")]
            if ws:
                self.rels.append(({k: t.get(k) for k in set(POI_COLS + ADR_COLS)}, ws))
                self.need.update(ws)


t0 = time.time()
R = Rels()
R.apply_file(PBF)
print(f"pass 1 klar {time.time() - t0:.0f}s, {len(R.rels)} relationer", flush=True)


class Main(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.adr, self.poi, self.county_lines, self.wc = [], [], {}, {}

    def emit(self, t, lat, lon):
        if not in_bb(lat, lon):
            return
        if is_addr(t):
            self.adr.append((lat, lon, [clean(t.get(k)) for k in ADR_COLS]))
        if is_poi(t):
            self.poi.append((lat, lon, [clean(t.get(k)) for k in POI_COLS]))

    def node(self, n):
        t = n.tags
        if len(t) and n.location.valid() and (is_addr(t) or is_poi(t)):
            self.emit(t, n.location.lat, n.location.lon)

    def way(self, w):
        wid = w.id
        if wid in R.county:
            self.county_lines[wid] = [(nd.lon, nd.lat) for nd in w.nodes if nd.location.valid()]
        t = w.tags
        if not (wid in R.need or (len(t) and (is_addr(t) or is_poi(t)))):
            return
        la = lo = n = 0
        for nd in w.nodes:
            if nd.location.valid():
                la += nd.location.lat
                lo += nd.location.lon
                n += 1
        if not n:
            return
        la, lo = la / n, lo / n
        if wid in R.need:
            self.wc[wid] = (la, lo)
        if len(t):
            self.emit(t, la, lo)


t0 = time.time()
M = Main()
M.apply_file(PBF, locations=True, idx="sparse_file_array," + IDX)
print(f"pass 2 klar {time.time() - t0:.0f}s: {len(M.adr)} adresser, {len(M.poi)} poi, {len(M.county_lines)} gränsvägar", flush=True)


class T(dict):
    def get(self, k, d=None):
        v = dict.get(self, k)
        return d if v is None else v


for tags, ws in R.rels:
    pts = [M.wc[w] for w in ws if w in M.wc]
    if pts:
        M.emit(T(tags), sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))

lines = [LineString(c) for c in M.county_lines.values() if len(c) >= 2]
county = unary_union(list(polygonize(unary_union(lines))))
print("länspolygon:", county.geom_type, round(county.area, 3), "kvadratgrader", flush=True)
pc = prep(county)


def write(fn, rows, cols):
    n = 0
    with open(fn, "w", encoding="utf-8") as f:
        f.write("\t".join(["@lat", "@lon"] + cols) + "\n")
        for lat, lon, vals in rows:
            if pc.contains(Point(lon, lat)):
                f.write(f"{lat:.6f}\t{lon:.6f}\t" + "\t".join(vals) + "\n")
                n += 1
    print(fn, n, "rader", flush=True)


write(WORK / "adr.tsv", M.adr, ADR_COLS)
write(WORK / "poi.tsv", M.poi, POI_COLS)
