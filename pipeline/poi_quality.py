"""Kvalitetssignaler för POI i Stockholms län: senaste ändring, version, berikande taggar."""
import csv, sys, osmium
from shapely.geometry import Point, shape
from shapely.prepared import prep
from shapely.ops import unary_union
import json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from paths import DATA, WORK, PBF
import build_osm as B

kom = json.load(open(DATA / "kommuner.geojson", encoding="utf-8"))
LAN = {"Botkyrka","Danderyds","Ekerö","Haninge","Huddinge","Järfälla","Lidingö","Nacka","Norrtälje","Nykvarns","Nynäshamns",
       "Salems","Sigtuna","Sollentuna","Solna","Stockholms","Sundbybergs","Södertälje","Tyresö","Täby","Upplands Väsby",
       "Upplands-Bro","Vallentuna","Vaxholms","Värmdö","Österåkers"}
county = prep(unary_union([shape(f["geometry"]) for f in kom["features"] if f["properties"]["name"].replace(" kommun","") in LAN]))
FLAGS = ["wikidata", "website", "opening_hours", "check_date", "phone", "brand", "addr:street"]

def cat(t):
    best = None
    for tag in B.TAG_ORDER:
        v = t.get(tag)
        if v in B.POI_CATS.get(tag, {}):
            c = B.POI_CATS[tag][v]
            if best is None or c[1] > best[1]: best = c
    return best

class H(osmium.SimpleHandler):
    def __init__(s, w): super().__init__(); s.w = w
    def out(s, kind, o, lat, lon):
        t = o.tags
        if "name" not in t: return
        c = cat(t)
        if not c or not county.contains(Point(lon, lat)): return
        s.w.writerow([kind, o.id, t["name"], c[0], o.version, o.timestamp.strftime("%Y-%m-%d"), f"{lat:.6f}", f"{lon:.6f}",
                      t.get("check_date") or t.get("survey:date") or "", len(t)] +
                     [int(k in t) for k in FLAGS] +
                     [int(any(k.startswith(("disused:", "was:", "abandoned:", "removed:")) for k, _ in t))])
    def node(s, n):
        if "name" in n.tags and n.location.valid(): s.out("n", n, n.location.lat, n.location.lon)
    def way(s, w):
        if "name" not in w.tags: return
        pts = [(nd.lat, nd.lon) for nd in w.nodes if nd.location.valid()]
        if pts: s.out("w", w, sum(p[0] for p in pts)/len(pts), sum(p[1] for p in pts)/len(pts))

with open(WORK / "poi_quality.tsv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, delimiter="\t")
    w.writerow(["typ", "id", "name", "kategori", "version", "senast", "lat", "lon", "check_date", "antal_taggar", *FLAGS, "livscykel"])
    H(w).apply_file(str(PBF), locations=True, idx="sparse_file_array," + str(WORK / "nodes_q.idx"))
