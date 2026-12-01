"""Bygger data/places.json från SL:s GTFS Regional (statisk).

  python build_index.py --download          # hämtar sl.zip med TRAFIKLAB_KEY
  python build_index.py --gtfs path/sl.zip  # använder en redan nedladdad fil

Steg: hållplatslägen grupperas till stopområden (parent_station), trafikslag och
antal avgångar räknas fram, och stopområden med samma namn inom 400 m slås ihop.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import os
import shutil
import sys
import time
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

from textutil import fold, haversine_km

GTFS_URL = "https://opendata.samtrafiken.se/gtfs/sl/sl.zip?key={key}"
MERGE_KM = 1.0  # Slussen T-bana/buss/båt ligger ~0,5 km isär, S:t Eriksgatan ~1 km


def route_type_to_mode(rt: int) -> str:
    if rt == 1 or 400 <= rt < 500:
        return "metro"
    if rt == 2 or 100 <= rt < 200:
        return "train"
    if rt == 0 or 900 <= rt < 1000:
        return "tram"
    if rt == 4 or 1000 <= rt < 1300:
        return "ferry"
    if rt == 3 or 200 <= rt < 300 or 700 <= rt < 800:
        return "bus"
    return "other"


def download(dest: Path) -> None:
    key = os.environ.get("TRAFIKLAB_KEY")
    if not key:
        sys.exit("Sätt TRAFIKLAB_KEY (statisk GTFS Regional-nyckel) först.")
    req = urllib.request.Request(GTFS_URL.format(key=key), headers={"Accept-Encoding": "gzip"})
    print("Hämtar GTFS Regional för SL …")
    with urllib.request.urlopen(req) as resp, open(dest, "wb") as out:
        src = gzip.GzipFile(fileobj=resp) if resp.headers.get("Content-Encoding") == "gzip" else resp
        shutil.copyfileobj(src, out)
    print(f"Sparad: {dest} ({dest.stat().st_size / 1e6:.1f} MB)")


def rows(zf: zipfile.ZipFile, name: str):
    with zf.open(name) as f:
        reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig"))
        header = next(reader)
        yield header
        yield from reader


def build(gtfs_path: Path) -> list[dict]:
    zf = zipfile.ZipFile(gtfs_path)

    it = rows(zf, "stops.txt")
    h = {c: i for i, c in enumerate(next(it))}
    stops, parent_of = {}, {}
    for r in it:
        lt = r[h["location_type"]] if "location_type" in h else ""
        sid = r[h["stop_id"]]
        if lt in ("", "0"):
            par = r[h["parent_station"]] if "parent_station" in h else ""
            parent_of[sid] = par or sid
            if not par:
                stops[sid] = r
        elif lt == "1":
            stops[sid] = r
    print(f"{len(stops)} stopområden, {len(parent_of)} hållplatslägen")

    it = rows(zf, "routes.txt")
    h2 = {c: i for i, c in enumerate(next(it))}
    route_mode = {r[h2["route_id"]]: route_type_to_mode(int(r[h2["route_type"]])) for r in it}

    it = rows(zf, "trips.txt")
    h3 = {c: i for i, c in enumerate(next(it))}
    trip_mode = {r[h3["trip_id"]]: route_mode.get(r[h3["route_id"]], "other") for r in it}

    t0 = time.time()
    it = rows(zf, "stop_times.txt")
    h4 = {c: i for i, c in enumerate(next(it))}
    ti, si = h4["trip_id"], h4["stop_id"]
    pu, do = h4.get("pickup_type"), h4.get("drop_off_type")
    weight = defaultdict(int)
    modes = defaultdict(set)
    n = 0
    for r in it:
        par = parent_of.get(r[si])
        if par is None:
            continue
        if pu is not None and do is not None and r[pu] == "1" and r[do] == "1":
            continue  # fordonet passerar utan att stanna (t.ex. Kymlinge)
        weight[par] += 1
        modes[par].add(trip_mode.get(r[ti], "other"))
        n += 1
    print(f"{n} stop_times på {time.time() - t0:.1f}s")

    sl = load_sl_sites()
    sh = h
    areas = []
    for sid, r in stops.items():
        # stopområden utan avgångar i datasetet (evenemang, säsong, ersättningstrafik) tas med
        # om de finns i SL:s hållplatsregister – annars är de troligen inaktuella
        if weight[sid] == 0 and not (sl and area_num(sid) in sl):
            continue
        areas.append({
            "id": sid,
            "name": r[sh["stop_name"]].strip(),
            "lat": float(r[sh["stop_lat"]]),
            "lon": float(r[sh["stop_lon"]]),
            "weight": weight[sid],
            "modes": modes[sid],
        })

    # hållplatser utan avgångar som ligger nära en trafikerad med samma första ord är oftast samma
    # plats under gammalt/annat namn ("Gubbängen T-stn" vid Gubbängen) -> namnet blir alias där
    live = [a for a in areas if a["weight"]]
    first = lambda n: (fold(n).split() or [""])[0]
    kept = []
    for a in areas:
        if a["weight"] == 0:
            near = [b for b in live if first(b["name"]) == first(a["name"])
                    and haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]) <= 0.25]
            if near:
                b = min(near, key=lambda b: haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]))
                if fold(a["name"]).strip() != fold(b["name"]).strip():
                    b.setdefault("extra_aliases", []).append(a["name"])
                b.setdefault("extra_ids", []).append(a["id"])
                continue
        kept.append(a)
    print(f"{len(areas) - len(kept)} hållplatser utan avgångar slogs ihop med en trafikerad granne")
    areas = kept

    # slå ihop samma namn inom MERGE_KM (t.ex. separata stopområden för buss och T-bana)
    by_name = defaultdict(list)
    for a in areas:
        by_name[fold(a["name"]).strip()].append(a)
    merged = []
    for group in by_name.values():
        group.sort(key=lambda a: -a["weight"])
        clusters: list[dict] = []
        for a in group:
            for c in clusters:
                if haversine_km(a["lat"], a["lon"], c["lat"], c["lon"]) <= MERGE_KM:
                    c["weight"] += a["weight"]
                    c["modes"] |= a["modes"]
                    c["ids"] += [a["id"]] + a.get("extra_ids", [])
                    c["extra_aliases"] = c.get("extra_aliases", []) + a.get("extra_aliases", [])
                    break
            else:
                clusters.append({**a, "ids": [a["id"]] + a.get("extra_ids", [])})
        merged += clusters

    order = ["metro", "train", "tram", "ferry", "bus", "other"]
    for m in merged:
        m["type"] = "stop"
        m.pop("extra_ids", None)
        m["modes"] = sorted(m["modes"] - {"other"} or ({"other"} if m["weight"] else set()), key=order.index)
        # SL:s namn och alias för stopområdena (t.ex. Norrtullsgatan -> Vanadisvägen/Norrtullsgatan)
        if sl or m.get("extra_aliases"):
            own, al = fold(m["name"]).strip(), []
            for a in m.pop("extra_aliases", []):
                if fold(a).strip() != own and fold(a).strip() not in {fold(x).strip() for x in al}:
                    al.append(a)
            for gid in m["ids"] if sl else []:
                site = sl.get(area_num(gid))
                for a in ([site["name"]] + site["aliases"]) if site and site["name"] else []:
                    if fold(a).strip() != own and fold(a).strip() not in {fold(x).strip() for x in al}:
                        al.append(a)
            if al:
                m["aliases"] = al

    from kommun import Kommuner
    kom = Kommuner()
    for m in merged:
        m["kommun"] = kom(m["lat"], m["lon"])

    # Namn som finns på flera ställen får en ledtråd: kommun om de ligger i olika
    # kommuner, annars närmaste station/knutpunkt.
    cutoff = sorted((m["weight"] for m in merged), reverse=True)[max(0, len(merged) // 30)]
    anchors = [m for m in merged if {"metro", "train", "tram"} & set(m["modes"]) or m["weight"] >= cutoff]
    same_name = defaultdict(list)
    for m in merged:
        same_name[fold(m["name"]).strip()].append(m)
    for m in merged:
        key = fold(m["name"]).strip()
        others = [o for o in same_name[key] if o is not m]
        if not others or {"metro", "train"} & set(m["modes"]):
            continue  # stationer är sin egen referens
        if m["kommun"] and all(o["kommun"] != m["kommun"] for o in others):
            m["hint"] = m["kommun"]
            continue
        near = min((a for a in anchors if fold(a["name"]).strip() != key),
                   key=lambda a: haversine_km(m["lat"], m["lon"], a["lat"], a["lon"]), default=None)
        if near:
            m["hint"] = near["name"]
    print(f"{len(merged)} platser efter sammanslagning")
    link_transfers(zf, parent_of, merged)
    return merged


LINK_KM = 0.7


def area_num(gtfs_id: str):
    """GTFS-stopområde 9021001010231000 -> SL:s stopområdesnummer 10231."""
    s = str(gtfs_id)
    return int(s[7:13]) if len(s) == 16 and s.startswith("9021001") else None


def load_sl_sites():
    """data/sl_sites.json (SL Transport-API /v1/sites) -> {stopområdesnummer: {name, aliases}}. None om filen saknas."""
    from paths import DATA
    p = DATA / "sl_sites.json"
    if not p.exists():
        print("data/sl_sites.json saknas – inga SL-alias, hållplatser utan avgångar tas inte med")
        return None
    sites = json.loads(p.read_text(encoding="utf-8"))
    nums = lambda site: [int(a.get("id") if isinstance(a, dict) else a) for a in site.get("stop_areas") or []
                         if (a.get("id") if isinstance(a, dict) else a) is not None]
    out = {}
    # En SL-site kan omfatta flera stopområden (T-Centralen omfattar även Stockholm City, Vattugatan …).
    # Alla stopområden räknas som kända (för hållplatser utan avgångar), men sitens namn och alias
    # läggs bara på ett stopområde: det enda, eller det med samma nummer som siten.
    for site in sites:
        for n in nums(site):
            out.setdefault(n, {"name": None, "aliases": []})
    for site in sites:
        ns = nums(site)
        target = ns[0] if len(ns) == 1 else (site.get("id") if site.get("id") in ns else None)
        if target is not None:
            out[target] = {"name": site.get("name", ""), "aliases": site.get("alias") or []}
    print(f"SL-register: {len(out)} stopområden, {sum(1 for v in out.values() if v['name'])} med namn/alias")
    return out


def link_transfers(zf: zipfile.ZipFile, parent_of: dict, merged: list[dict]) -> None:
    """Bytespunkter från transfers.txt: t.ex. Vaxholm (båt) <-> Västerhamnsplan (buss).
    Varje plats får 'links' = [[namn, meter, [trafikslag]]] och 'link_modes' = trafikslag
    som bara finns via byte."""
    if "transfers.txt" not in zf.namelist():
        return
    place_of = {}
    for m in merged:
        for i in m["ids"]:
            place_of[i] = m
    it = rows(zf, "transfers.txt")
    h = {c: i for i, c in enumerate(next(it))}
    pairs = set()
    for r in it:
        a = place_of.get(parent_of.get(r[h["from_stop_id"]], r[h["from_stop_id"]]))
        b = place_of.get(parent_of.get(r[h["to_stop_id"]], r[h["to_stop_id"]]))
        if a is not None and b is not None and a is not b:
            pairs.add((id(a), id(b)))
            pairs.add((id(b), id(a)))
    # manuella par som är samma station men saknar koppling i transfers.txt (se same_stations.json)
    extra = Path(__file__).with_name("same_stations.json")
    forced = set()
    if extra.exists():
        by_name = defaultdict(list)
        for m in merged:
            by_name[m["name"]].append(m)
        for x, y in json.loads(extra.read_text(encoding="utf-8"))["pairs"]:
            for a in by_name.get(x, []):
                for b in by_name.get(y, []):
                    if haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]) <= 1.0:
                        pairs.update({(id(a), id(b)), (id(b), id(a))})
                        forced.update({(id(a), id(b)), (id(b), id(a))})
    by_id = {id(m): m for m in merged}
    order = ["metro", "train", "tram", "ferry", "bus"]
    n = 0
    for ia, ib in pairs:
        a, b = by_id[ia], by_id[ib]
        d = haversine_km(a["lat"], a["lon"], b["lat"], b["lon"])
        if d > LINK_KM and (ia, ib) not in forced:
            continue
        same = int((ia, ib) in forced or same_place(a, b, d))
        a.setdefault("links", []).append([b["name"], round(d * 1000), b["modes"], same, b["weight"]])
        n += 1
    for m in merged:
        own = set(m["modes"])
        m["links"] = sorted(m.get("links", []), key=lambda x: (-x[3], x[1]))
        same_m = {x for l in m["links"] if l[3] for x in l[2]} - own - {"other"}
        near_m = {x for l in m["links"] if not l[3] for x in l[2]} - own - same_m - {"other"}
        m["same_modes"] = sorted(same_m, key=order.index)
        m["link_modes"] = sorted(near_m, key=order.index)
        # popularitet: samma station räknas fullt, närliggande till en fjärdedel
        m["rank_weight"] = m["weight"] + sum(l[4] if l[3] else l[4] * 0.25 for l in m["links"])
    print(f"{n} bytesrelationer inom {LINK_KM} km: "
          f"{sum(1 for m in merged if m['same_modes'])} platser får trafikslag från samma station, "
          f"{sum(1 for m in merged if m['link_modes'])} från närliggande")


RAIL = {"metro", "train", "tram"}


def base_name(name: str) -> str:
    """'Breviks station' -> 'brevik station', 'Kista' -> 'kista' (genitiv-s bort på första ordet)."""
    toks = fold(name).split()
    if toks and toks[0].endswith("s") and len(toks) > 1:
        toks[0] = toks[0][:-1]
    return " ".join(toks)


def same_place(a: dict, b: dict, d_km: float) -> bool:
    """Samma station/knutpunkt: nära och antingen spår<->spår eller namn = namn + tillägg."""
    if d_km > 0.25:
        return False
    if RAIL & set(a["modes"]) and RAIL & set(b["modes"]):
        return True
    na, nb = base_name(a["name"]), base_name(b["name"])
    return (nb + " ").startswith(na + " ") or (na + " ").startswith(nb + " ")


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--download", action="store_true")
    g.add_argument("--gtfs", type=Path)
    from paths import DATA
    ap.add_argument("--out", type=Path, default=DATA / "places.json")
    args = ap.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    gtfs = args.gtfs
    if args.download:
        from paths import WORK
        gtfs = WORK / "sl.zip"
        download(gtfs)
    places = build(gtfs)
    args.out.write_text(json.dumps({
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": str(gtfs),
        "places": places,
    }, ensure_ascii=False), encoding="utf-8")
    print(f"Skrev {args.out}")


if __name__ == "__main__":
    main()
