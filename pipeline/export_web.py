"""Skriver web/places.json (kompakt format för sida och server) från data/places.json.
Rad: [namn, lat, lon, avgångar, trafikslag-bitar, ledtråd, kommun, byten[[namn, meter, bitar, samma_station]], rankvikt, SL-alias]"""
import json
from paths import DATA, WEB

BITS = {"metro": 1, "train": 2, "tram": 4, "ferry": 8, "bus": 16, "other": 32}
b = lambda ms: sum(BITS[m] for m in ms)
places = json.load(open(DATA / "places.json", encoding="utf-8"))["places"]
rows = [[p["name"], round(p["lat"], 5), round(p["lon"], 5), p["weight"], b(p["modes"]), p.get("hint") or 0, p.get("kommun") or 0,
         [[l[0], l[1], b(l[2]), l[3]] for l in p.get("links", [])], round(p.get("rank_weight", p["weight"])),
         p.get("aliases") or 0] for p in places]
(WEB / "places.json").write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]\n", encoding="utf-8")
import datetime
(WEB / "meta.json").write_text(json.dumps({"stops_updated": datetime.date.today().isoformat()}) + "\n", encoding="utf-8")
print(f"Skrev web/places.json ({len(rows)} hållplatser) och web/meta.json")
