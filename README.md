# Platsuppslag – testbänk och typeahead-API

**Testbänk:** https://navet-api.fly.dev/platsuppslag/ · **API:** https://navet-api.fly.dev/api/places?q=skärh
(gamla adressen platsuppslag.fly.dev skickas vidare dit, se `vidarekoppling.mjs`)

Prototyp för platsuppslag (typeahead) som på sl.se: hållplatser, adresser och platser (POI) i Stockholms län.
Sökmotorn (`web/search.js`) och datan i `web/` läses av navet-api, som kör API:t och serverar testbänken. Lokalt: `npm start` (server.mjs).

- **Testbänk** (`web/`): sökfält, poängfördelning per träff, testsvit och beskrivning av rankningen. API-adressen står i `web/config.json`
  (lokalt på `localhost` används samma server).
- **API** (`server.mjs`): `GET /api/places?q=skärh&limit=8&types=stop,poi,address`.
- **Datapipeline** (`pipeline/`): bygger datafilerna i `web/` från SL:s GTFS, OpenStreetMap, Overture Maps och Skolverket.

Allt i `web/` är färdigbyggt och versionerat. Pipelinen behöver bara köras för att uppdatera datan.

## Köra lokalt

```bash
npm start          # http://localhost:8080 (Node 20+, inga beroenden)
npm test           # testsviten i web/tests.txt mot sökmotorn
```

## Publicera

### Fly.io (vidarekoppling)

`platsuppslag.fly.dev` skickar bara vidare till navet-api (`vidarekoppling.mjs`): `/api/…` till samma sökväg där,
allt annat till testbänken. Deployas av `.github/workflows/fly.yml` när vidarekopplingen ändras. Kräver repository secret **`FLY`**
(Settings → Secrets and variables → Actions) med en Fly-organisationsnyckel (`fly tokens create org`).
Appen (`app` i `fly.toml`) skapas automatiskt första gången.

`fly.toml` kör i Stockholm (`arn`), stänger av maskinen när den inte används och startar den vid nästa anrop
(första anropet efter vila tar några sekunder). Vidarekopplingen behöver bara 256 MB.

## API

`GET /api/places`

| Parameter | Standard | Beskrivning |
|---|---|---|
| `q` | – | Söksträng (max 100 tecken) |
| `limit` | 8 | Antal träffar, 1–50 |
| `types` | `stop,poi,address` | Kommaseparerat: `stop`, `poi` (besöksmål), `address`, `extra` (POI utanför grundurvalet: restauranger, kaféer, butiker, kyrkor, vårdcentraler m.m.) |
| `poi_penalty`, `address_penalty` | 250, 300 | Typavdrag (för att testa ranking) |
| `debug` | – | `1` ger alla fält inklusive poängfördelning (`parts`), byten och vikter |

```json
{
  "query": "vaxh",
  "took_ms": 1.7,
  "results": [
    { "id": "s140", "type": "stop", "name": "Vaxholm", "hint": "Vaxholm",
      "modes": ["ferry"], "nearbyModes": ["bus"], "lat": 59.40185, "lon": 18.35543, "score": 750.7 }
  ]
}
```

- `hint` är kommun för hållplatser och ort för adresser/platser.
- `modes` är trafikslag på hållplatsen, inklusive samma station (T-Centralen ↔ Stockholm City).
- `nearbyModes` är trafikslag via byte i närheten.
- `category` (för POI) och `typo: true` (stavfelsträff) visas bara när de är relevanta.

CORS är öppet (`*`) så att API:t kan anropas från andra sidor under test.
`GET /api/health` returnerar antal poster per typ.

## Hur rankningen fungerar

Se sektionen *Så rankas träffarna* i testbänken. Logiken finns i `web/search.js` (`scoreVariant` och `rank`).
Testfall läggs till i `web/tests.txt` (`sökning => förväntad förstaträff`). Alias finns i `web/aliases.json`.
Par av hållplatser som ska räknas som samma station läggs i `pipeline/same_stations.json`.
`pipeline/compare_sl_sites.py` jämför våra hållplatser med SL:s register (`data/sl_jamforelse.csv`).

## Uppdatera datan

### Automatiskt (GitHub Actions)

`.github/workflows/data.yml` uppdaterar hållplatserna varje natt och allt (SL:s hållplatsregister, OSM, adresser, POI-kontroll) på söndagar,
kör testsviten och committar bara om datan ändrats. navet-api läser den nya datan härifrån.
GTFS hämtas från navets datarelease (`bangzulu/navet`), så ingen Trafiklab-nyckel behövs.
Kör manuellt under **Actions → Uppdatera data → Run workflow** (kryssa i *full* för allt).

### Lokalt

```bash
make install                      # Python-beroenden (osmium, shapely, rapidfuzz, pyarrow, requests)
make all                          # ~25 min: kommuner, hållplatser, OSM, POI-kvalitet
npm test
```

Stegen var för sig, se `Makefile`:

| Steg | Skript | Resultat |
|---|---|---|
| Kommungränser | `extract_kommuner.py` | `data/kommuner.geojson` |
| SL:s sitenamn och synonymer | `import_sl_register.py alla_sites.rpt synonymer.rpt` (manuellt, från SL:s export) | `data/sl_register.json` |
| SL:s stopområden per site | `fetch_sl_sites.py` (veckovis) | `data/sl_sites.json` |
| Hållplatser | `build_index.py`, `export_web.py` | `data/places.json`, `web/places.json` |
| Adresser + POI | `extract_osm.py`, `build_osm.py` | `web/streets.json`, `data/pois_all.json` |
| Gallring | `poi_quality.py`, `gallra_poi.py` | `data/pois_kept.json`, `data/pois_gallrade.json`, `data/gallring.csv` |
| Kontroll | `poi_neighbourhood.py`, `overture_fetch.py`, `skolverket_match.py`, `match_overture.py`, `verify_poi.py` | `web/pois.json` (besöksmål), `web/pois_tillval.json`, `data/poi_review.csv` |

Stora arbetsfiler (Sverige-PBF ~1 GB, GTFS-zip, nodindex) hamnar i `work/` och versioneras inte.
`overture_fetch.py` och `skolverket_match.py` kräver nätverksåtkomst till Overtures S3-bucket respektive `api.skolverket.se`.

## Datakällor och licenser

Se [DATA.md](DATA.md).
