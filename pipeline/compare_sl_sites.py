"""Jämför SL:s hållplatsregister (Transport-API /v1/sites?expand=true) med hållplatserna i data/places.json (GTFS Regional).

  python compare_sl_sites.py [sökväg till sl_sites.json]   -> data/sl_jamforelse.csv + sammanfattning

Koppling: GTFS-stopområdets id 9021001 0XXXXX 000 innehåller SL:s stopområdesnummer XXXXX,
som också finns i varje SL-site (stop_areas). Saknas koppling via id provas samma namn inom 300 m.
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from paths import DATA  # noqa: E402
from textutil import fold, haversine_km  # noqa: E402


def area_num(gtfs_id: str):
    """9021001010231000 -> 10231"""
    s = str(gtfs_id)
    return int(s[7:13]) if len(s) == 16 and s.startswith("9021001") else None


def site_areas(site):
    out = []
    for a in site.get("stop_areas") or []:
        if isinstance(a, dict):
            if a.get("id") is not None:
                out.append((int(a["id"]), a.get("name"), a.get("type")))
        else:
            out.append((int(a), None, None))
    return out


def main(path):
    sites = json.load(open(path, encoding="utf-8"))
    if isinstance(sites, dict):
        sites = sites.get("sites") or sites.get("data") or []
    places = json.load(open(DATA / "places.json", encoding="utf-8"))["places"]

    by_area = {}
    for i, p in enumerate(places):
        for gid in p.get("ids", []):
            n = area_num(gid)
            if n is not None:
                by_area[n] = i
    by_name = defaultdict(list)
    for i, p in enumerate(places):
        by_name[fold(p["name"]).strip()].append(i)

    rows, matched_places = [], set()
    stats = Counter()
    for s in sites:
        name = (s.get("name") or "").strip()
        lat, lon = s.get("lat"), s.get("lon")
        areas = site_areas(s)
        hits = {by_area[a] for a, _, _ in areas if a in by_area}
        how = "id"
        if not hits and lat is not None:
            hits = {i for i in by_name.get(fold(name).strip(), [])
                    if haversine_km(lat, lon, places[i]["lat"], places[i]["lon"]) < 0.3}
            how = "namn+plats"
        if not hits:
            near = None
            if lat is not None:
                near = min(places, key=lambda p: haversine_km(lat, lon, p["lat"], p["lon"]))
            status = "saknas hos oss"
            ours = ""
            note = f"närmast: {near['name']} ({round(haversine_km(lat, lon, near['lat'], near['lon']) * 1000)} m)" if near else ""
        else:
            matched_places |= hits
            ours = " | ".join(sorted({places[i]["name"] for i in hits}))
            same = fold(name).strip() in {fold(places[i]["name"]).strip() for i in hits}
            status = "samma namn" if same else "annat namn"
            note = f"kopplad via {how}"
        stats[status] += 1
        rows.append([s.get("id"), name, s.get("abbreviation") or "", lat, lon,
                     ";".join(str(a) for a, _, _ in areas), status, ours, note])

    for i, p in enumerate(places):
        if i not in matched_places:
            stats["bara hos oss"] += 1
            rows.append(["", "", "", p["lat"], p["lon"], ";".join(str(area_num(g)) for g in p.get("ids", [])),
                         "bara hos oss", p["name"], f"{p['weight']} avgångar, {','.join(p['modes'])}"])

    out = DATA / "sl_jamforelse.csv"
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sl_site_id", "sl_namn", "sl_förkortning", "lat", "lon", "stopområden", "status", "vårt namn", "kommentar"])
        w.writerows(sorted(rows, key=lambda r: (r[6], r[1] or r[7])))
    print(f"SL-sites: {len(sites)} · våra hållplatser: {len(places)}")
    for k, v in stats.most_common():
        print(f"  {k}: {v}")
    slash = [r for r in rows if r[1] and "/" in r[1]]
    print(f"  SL-namn med '/': {len(slash)}, varav saknas hos oss: {sum(1 for r in slash if r[6] == 'saknas hos oss')}")
    print("Skrev", out)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else DATA / "sl_sites.json")
