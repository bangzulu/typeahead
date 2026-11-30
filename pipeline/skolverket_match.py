"""Steg 4: matchar gallrade skolor/förskolor mot Skolverkets skolenhetsregister -> data/skolverket_match.json.
Registret innehåller skolenheter (inte rena förskolor). Kräver åtkomst till api.skolverket.se.

  pip install requests rapidfuzz
  python skolverket_match.py
"""
import json, math, re, unicodedata
import requests
from rapidfuzz import fuzz
from paths import DATA

U = "https://api.skolverket.se/skolenhetsregistret/v2/school-units"
GEN = {"skola", "skolan", "forskola", "forskolan", "grundskola", "och", "fritidshem", "f", "9", "gr", "gym", "ab"}


def fold(s): return "".join(unicodedata.normalize("NFKD", c)[0] for c in s.lower())
def norm(s): return " ".join(t for t in re.sub(r"[^a-z0-9 ]", " ", fold(s)).split() if t not in GEN)
def km(a, b, c, d):
    r = math.pi / 180
    x = math.sin((c - a) * r / 2) ** 2 + math.cos(a * r) * math.cos(c * r) * math.sin((d - b) * r / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


units = requests.get(U, timeout=60).json()["data"]["attributes"]
ours = [g for g in json.load(open(DATA / "pois_gallrade.json", encoding="utf-8")) if g[1] in ("Skola", "Förskola")]
cache, out = {}, {}
for name, cat, lat, lon, *_ in ours:
    n = norm(name)
    if not n:
        continue
    best = None
    for u in [u for u in units if fuzz.token_set_ratio(n, norm(u["name"])) >= 90][:12]:
        c = u["schoolUnitCode"]
        if c not in cache:
            a = requests.get(f"{U}/{c}", timeout=20).json()["data"]["attributes"]
            g = [x["geoCoordinates"] for x in a.get("addresses", []) if x.get("geoCoordinates")]
            cache[c] = (a["status"], a["displayName"], float(g[0]["latitude"]), float(g[0]["longitude"])) if g else None
        v = cache[c]
        if v and (d := km(lat, lon, v[2], v[3])) <= 0.4 and (best is None or (v[0] == "AKTIV", -d) > (best[0] == "AKTIV", -best[3])):
            best = (v[0], v[1], c, d)
    if best:
        out[f"{name}|{lat}|{lon}"] = {"name": best[1], "status": best[0], "dist": round(best[3] * 1000), "code": best[2]}
json.dump(out, open(DATA / "skolverket_match.json", "w", encoding="utf-8"), ensure_ascii=False)
print(f"{len(out)} av {len(ours)} skolor/förskolor matchade")
