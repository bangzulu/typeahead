"""Hämtar SL:s hållplatsregister (Transport-API /v1/sites, öppet utan nyckel) -> data/sl_sites.json.

Används av build_index.py för SL:s namn och alias (t.ex. Norrtullsgatan = Vanadisvägen/Norrtullsgatan)
och för att avgöra vilka hållplatser utan avgångar i GTFS som ändå finns hos SL.
Körs veckovis av .github/workflows/data.yml. Skriver bara om svaret ser rimligt ut.
"""
import json
import sys
import urllib.request

from paths import DATA

URL = "https://transport.integration.sl.se/v1/sites"
MIN_SITES = 5000

req = urllib.request.Request(URL, headers={"Accept": "application/json", "User-Agent": "platsuppslag-pipeline"})
with urllib.request.urlopen(req, timeout=60) as r:
    sites = json.load(r)
if not isinstance(sites, list) or len(sites) < MIN_SITES or not all("id" in s and "name" in s for s in sites[:50]):
    sys.exit(f"Oväntat svar från {URL} ({type(sites).__name__}, {len(sites) if isinstance(sites, list) else '?'} poster) – behåller befintlig fil")
sites.sort(key=lambda s: s["id"])
(DATA / "sl_sites.json").write_text(json.dumps(sites, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
print(f"Skrev data/sl_sites.json ({len(sites)} hållplatser, {sum(1 for s in sites if s.get('alias'))} med alias)")
