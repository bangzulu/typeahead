"""Bygger web/streets.json och data/pois_all.json från CSV i Overpass-format (tab-separerad, se extract_osm.py).

  python build_osm.py --addresses adresser.csv --pois poi.csv

Adresser grupperas per gata och ort (en sökbar post per gata, husnumren
ligger i posten). POI filtreras till kategorier som är rimliga resmål.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

from textutil import fold, haversine_km

csv.field_size_limit(sys.maxsize)

# OSM-tagg -> (svensk etikett, vikt 1–5). Vitlista: allt annat ignoreras.
POI_CATS = {
    "amenity": {
        "hospital": ("Sjukhus", 5), "university": ("Universitet", 5), "college": ("Högskola", 4),
        "theatre": ("Teater", 4), "arts_centre": ("Kulturhus", 3), "cinema": ("Biograf", 3),
        "library": ("Bibliotek", 3), "townhall": ("Kommunhus", 3), "concert_hall": ("Konserthus", 4),
        "ferry_terminal": ("Färjeterminal", 3), "marketplace": ("Torg", 2), "school": ("Skola", 2),
        "clinic": ("Vårdcentral", 2), "place_of_worship": ("Kyrka/samfund", 2), "police": ("Polis", 2),
        "community_centre": ("Föreningslokal", 1), "doctors": ("Vård", 1), "dentist": ("Tandvård", 1),
        "pharmacy": ("Apotek", 1), "post_office": ("Post", 1), "kindergarten": ("Förskola", 1),
        "restaurant": ("Restaurang", 1), "cafe": ("Kafé", 1), "pub": ("Pub", 1), "bar": ("Bar", 1),
        "nightclub": ("Nattklubb", 1), "fast_food": ("Snabbmat", 0.5), "fuel": ("Bensinstation", 0.5),
        "bank": ("Bank", 0.5), "exhibition_centre": ("Mässhall", 4),
    },
    "tourism": {
        "museum": ("Museum", 5), "zoo": ("Djurpark", 5), "theme_park": ("Nöjespark", 5),
        "aquarium": ("Akvarium", 4), "attraction": ("Sevärdhet", 4), "hotel": ("Hotell", 2),
        "gallery": ("Galleri", 2), "hostel": ("Vandrarhem", 1), "camp_site": ("Camping", 1),
        "viewpoint": ("Utsiktsplats", 1), "chalet": ("Stuga", 1),
    },
    "leisure": {
        "stadium": ("Arena", 5), "park": ("Park", 3), "nature_reserve": ("Naturreservat", 2),
        "sports_centre": ("Sporthall", 2), "swimming_pool": ("Bad", 2), "ice_rink": ("Ishall", 2),
        "golf_course": ("Golfbana", 2), "marina": ("Marina", 1),
    },
    "shop": {"mall": ("Köpcentrum", 4), "department_store": ("Varuhus", 3), "supermarket": ("Matbutik", 1)},
    "healthcare": {"hospital": ("Sjukhus", 5), "clinic": ("Vårdcentral", 2), "centre": ("Vårdcentral", 2)},
    "historic": {"castle": ("Slott", 4), "manor": ("Herrgård", 2), "church": ("Kyrka", 2), "monument": ("Monument", 1)},
    "natural": {"beach": ("Strand", 2)},
    "office": {"government": ("Myndighet", 2)},
    "sport": {"swimming": ("Bad", 2)},
}
TAG_ORDER = ["tourism", "leisure", "amenity", "healthcare", "shop", "historic", "natural", "office", "sport"]

# Grundurval: POI med någon av dessa taggar är sökbara som standard (web/pois.json).
# Alla andra kategorier ligger i web/pois_tillval.json och söks bara när användaren väljer det.
BASE_TAGS = {
    ("amenity", "exhibition_centre"), ("amenity", "hospital"), ("amenity", "library"), ("amenity", "school"),
    ("amenity", "theatre"), ("amenity", "townhall"), ("amenity", "university"), ("historic", "castle"),
    ("leisure", "park"), ("leisure", "sports_centre"), ("leisure", "stadium"), ("leisure", "swimming_pool"),
    ("natural", "beach"), ("office", "government"), ("shop", "mall"), ("sport", "swimming"),
    ("tourism", "attraction"), ("tourism", "chalet"), ("tourism", "hotel"), ("tourism", "museum"),
    ("tourism", "theme_park"), ("tourism", "viewpoint"),
    ("healthcare", "hospital"),  # samma sak som amenity=hospital
}
BASE_LABELS = {POI_CATS[k][v][0] for k, v in BASE_TAGS}


def pick_cat(get):
    """Välj kategori för en POI. Grundurvalets taggar går före, sedan högst vikt."""
    best = None
    for tag in TAG_ORDER:
        v = (get(tag) or "").strip()
        if v in POI_CATS.get(tag, {}):
            c = POI_CATS[tag][v]
            key = ((tag, v) in BASE_TAGS, c[1])
            if best is None or key > best[0]:
                best = (key, c)
    return best[1] if best else None


def expand_housenumber(n: str) -> list[str]:
    """'242-248' -> 242,244,246,248 · '7A-F' -> 7A..7F · '45AB' / '47A&B' -> 45A,45B · '11&13' / '5-7-9' -> 11,13."""
    import re
    p = re.sub(r"\s+", "", n).upper().replace("–", "-")
    m = re.fullmatch(r"(\d+)-(\d+)", p)
    if m:
        a, b = int(m[1]), int(m[2])
        if a < b <= a + 60:
            step = 2 if a % 2 == b % 2 else 1
            return [str(x) for x in range(a, b + 1, step)]
        return [n]
    m = re.fullmatch(r"(\d+)([A-Z])-(?:\d+)?([A-Z])", p)
    if m and m[2] < m[3]:
        return [f"{m[1]}{chr(c)}" for c in range(ord(m[2]), ord(m[3]) + 1)]
    m = re.fullmatch(r"(\d+)([A-Z])&?([A-Z])", p) or re.fullmatch(r"(\d+)([A-Z])&\d*([A-Z])", p)
    if m:
        return [f"{m[1]}{m[2]}", f"{m[1]}{m[3]}"]
    if re.fullmatch(r"\d+[A-Z]?([&-]\d+[A-Z]?)+", p):
        return re.split(r"[&-]", p)
    return [n]


def read_tsv(path: Path):
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            try:
                r["_lat"], r["_lon"] = float(r["@lat"]), float(r["@lon"])
            except (KeyError, ValueError, TypeError):
                continue
            yield r


class Grid:
    """Snabb närmaste-granne över hållplatser (för ortledtråd när addr:city saknas)."""
    def __init__(self, pts, cell=0.02):
        self.cell, self.g = cell, defaultdict(list)
        for p in pts:
            self.g[(int(p["lat"] / cell), int(p["lon"] / cell))].append(p)

    def nearest(self, lat, lon):
        ci, cj = int(lat / self.cell), int(lon / self.cell)
        for rad in range(1, 6):
            cand = [p for di in range(-rad, rad + 1) for dj in range(-rad, rad + 1) for p in self.g.get((ci + di, cj + dj), [])]
            if cand:
                return min(cand, key=lambda p: haversine_km(lat, lon, p["lat"], p["lon"]))
        return None


def build_streets(path: Path, grid: Grid, kom):
    groups = defaultdict(list)
    for r in read_tsv(path):
        street, num = (r.get("addr:street") or "").strip(), (r.get("addr:housenumber") or "").strip()
        if not street or not num or len(fold(street).strip()) < 3 or street == street.lower():
            continue  # tomma namn och inmatningsfel som "sto" (svenska gatunamn har versal)
        for part in num.replace(";", ",").split(","):
            for n in expand_housenumber(part.strip()) if part.strip() else []:
                city = (r.get("addr:city") or "").strip()
                city = city.title() if city.isupper() else city  # "ORNÖ" -> "Ornö"
                groups[(fold(street).strip(), city)].append((street, n, r["_lat"], r["_lon"]))

    # adresser utan ort: lägg dem på samma gata med ort inom 2 km om den finns
    with_city = defaultdict(list)
    for (fs, city), rows in groups.items():
        if city:
            mid = rows[len(rows) // 2]
            with_city[fs].append((city, mid[2], mid[3]))
    for key in [k for k in groups if not k[1]]:
        rest = []
        for row in groups[key]:
            near = [c for c in with_city.get(key[0], []) if haversine_km(row[2], row[3], c[1], c[2]) < 2.0]
            if near:
                groups[(key[0], min(near, key=lambda c: haversine_km(row[2], row[3], c[1], c[2]))[0])].append(row)
            else:
                rest.append(row)
        groups[key] = rest

    out = []
    for (_, city), rows in groups.items():
        if not rows:
            continue
        # samma gatunamn utan ort kan ligga på flera ställen: klustra på 2 km
        clusters: list[list] = []
        for row in rows:
            for c in clusters:
                if haversine_km(row[2], row[3], c[0][2], c[0][3]) < 2.0 or city:
                    c.append(row)
                    break
            else:
                clusters.append([row])
        for c in clusters:
            # vanligaste stavningen; vid lika: färre versaler (svensk praxis "Tumba torg"), sedan alfabetiskt
            name = max(sorted({r[0] for r in c}), key=lambda s: (sum(1 for r in c if r[0] == s), -sum(ch.isupper() for ch in s)))
            nums = {}
            for _, n, lat, lon in c:
                nums.setdefault(fold(n).replace(" ", ""), (n, lat, lon))
            lat = sorted(r[2] for r in c)[len(c) // 2]
            lon = sorted(r[3] for r in c)[len(c) // 2]
            hint = city or kom(lat, lon) or ((grid.nearest(lat, lon) or {}).get("name", ""))
            enc = [[n, round((la - lat) * 1e5), round((lo - lon) * 1e5)] for n, la, lo in nums.values()]
            out.append([name, hint, len(nums), round(lat, 5), round(lon, 5), enc])
    return out


def build_pois(path: Path, grid: Grid, anchors: Grid, kom):
    raw = []
    for r in read_tsv(path):
        name = (r.get("name") or "").strip()
        if not name:
            continue
        cat = pick_cat(r.get)
        if cat is None:
            continue
        raw.append((name, cat[0], cat[1], r["_lat"], r["_lon"], (r.get("addr:city") or "").strip()))

    # dubbletter (nod + byggnad för samma sak) inom 300 m
    by_key = defaultdict(list)
    for p in raw:
        by_key[(fold(p[0]).strip(), p[1])].append(p)
    out = []
    for (fname, _), ps in by_key.items():
        kept = []
        for p in sorted(ps, key=lambda p: -p[2]):
            if any(haversine_km(p[3], p[4], k[3], k[4]) < 0.3 for k in kept):
                continue
            kept.append(p)
        for name, label, w, lat, lon, city in kept:
            # en POI som bara heter som hållplatsen intill tillför inget
            near = grid.nearest(lat, lon)
            if near and fold(near["name"]).strip() == fname and haversine_km(lat, lon, near["lat"], near["lon"]) < 0.3:
                continue
            hint = city or kom(lat, lon) or (anchors.nearest(lat, lon) or {}).get("name", "")
            if fold(hint).strip() and fold(hint).strip() in fname:
                hint = kom(lat, lon) or ""  # "Danderyds sjukhus (Danderyds sjukhus)" -> (Danderyd)
            out.append([name, label, round(lat, 5), round(lon, 5), hint, w])
    return out


def write_lines(path: Path, rows):
    path.write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]\n", encoding="utf-8")
    print(f"Skrev {path} ({len(rows)} rader, {path.stat().st_size / 1e6:.1f} MB)")


def main():
    from paths import DATA, WEB, WORK
    ap = argparse.ArgumentParser()
    ap.add_argument("--addresses", type=Path, default=WORK / "adr.tsv")
    ap.add_argument("--pois", type=Path, default=WORK / "poi.tsv")
    ap.add_argument("--places", type=Path, default=DATA / "places.json")
    ap.add_argument("--outdir", type=Path, default=WEB)
    a = ap.parse_args()
    stops = json.loads(a.places.read_text(encoding="utf-8"))["places"]
    grid = Grid(stops)
    # ledtråd = närmaste station/knutpunkt (T, J, L/S eller topp 10 % trafik)
    cut = sorted((s["weight"] for s in stops), reverse=True)[len(stops) // 10]
    anchors = Grid([s for s in stops if {"metro", "train", "tram"} & set(s["modes"]) or s["weight"] >= cut], cell=0.05)
    from kommun import Kommuner
    kom = Kommuner()
    if a.addresses:
        write_lines(a.outdir / "streets.json", build_streets(a.addresses, anchors, kom))
    if a.pois:
        write_lines(DATA / "pois_all.json", build_pois(a.pois, grid, anchors, kom))


if __name__ == "__main__":
    main()
