"""Kommunuppslag för en punkt (från data/kommuner.geojson, se extract_kommuner.py)."""
import json
from pathlib import Path

from shapely.geometry import Point, shape
from shapely.strtree import STRtree

KEEP_S = {"Strängnäs"}


def short(name: str) -> str:
    n = name.replace(" kommun", "")
    return n[:-1] if n.endswith("s") and n not in KEEP_S else n


class Kommuner:
    def __init__(self, path=None):
        from paths import DATA
        p = Path(path) if path else DATA / "kommuner.geojson"
        self.ok = p.exists()
        if not self.ok:
            return
        feats = json.loads(p.read_text(encoding="utf-8"))["features"]
        self.geoms = [shape(f["geometry"]) for f in feats]
        self.names = [short(f["properties"]["name"]) for f in feats]
        self.tree = STRtree(self.geoms)

    def __call__(self, lat, lon):
        if not self.ok:
            return None
        pt = Point(lon, lat)
        for i in self.tree.query(pt):
            if self.geoms[i].contains(pt):
                return self.names[i]
        i = self.tree.nearest(pt)  # punkter i vatten/precis utanför gränsen
        return self.names[i] if i is not None else None
