# Platsuppslag – testbänk och typeahead-API

**Testbänk:** https://bangzulu.github.io/typeahead/ · **API:** https://typeahead-bangzulu.fly.dev/api/places?q=skärh

Prototyp för platsuppslag (typeahead) som på sl.se: hållplatser, adresser och platser (POI) i Stockholms län.
Sökmotorn (`web/search.js`) körs i ett litet Node-API på Fly, och testbänken anropar API:t.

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

### GitHub Pages (bara testbänken, statisk)

```bash
git init && git add . && git commit -m "Platsuppslag: testbänk och API"
gh repo create typeahead --public --source . --push
```

Slå sedan på **Settings → Pages → Source: GitHub Actions**. Workflowen `.github/workflows/pages.yml`
kör testerna och publicerar `web/` vid varje push till `main`.
Pages är gratis för publika repon. För privata repon krävs GitHub Pro, och sidan blir publik ändå.

### Fly.io (API + testbänk)

Deployas automatiskt av `.github/workflows/fly.yml` vid varje push till `main`. Engångsinställning:

```bash
fly apps create typeahead-bangzulu                  # namnet i fly.toml
fly tokens create deploy -a typeahead-bangzulu      # kopiera nyckeln
```

Lägg nyckeln som repository secret **`FLY_API_TOKEN`** (Settings → Secrets and variables → Actions).

`fly.toml` kör i Stockholm (`arn`), stänger av maskinen när den inte används och startar den vid nästa anrop
(första anropet efter vila tar några sekunder). Indexet använder ~220 MB, så maskinen har 512 MB.

## API

`GET /api/places`

| Parameter | Standard | Beskrivning |
|---|---|---|
| `q` | – | Söksträng (max 100 tecken) |
| `limit` | 8 | Antal träffar, 1–50 |
| `types` | alla | Kommaseparerat: `stop`, `poi`, `address` |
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

## Uppdatera datan

### Automatiskt (GitHub Actions)

`.github/workflows/data.yml` uppdaterar hållplatserna varje natt och allt (OSM, adresser, POI-kontroll) på söndagar,
kör testsviten och committar bara om datan ändrats. Därefter publiceras Pages om.
Kräver repository secret **`TL`** med en Trafiklab-nyckel för statisk GTFS Regional.
Kör manuellt under **Actions → Uppdatera data → Run workflow** (kryssa i *full* för allt).

### Lokalt

```bash
make install                      # Python-beroenden (osmium, shapely, rapidfuzz, pyarrow, requests)
export TRAFIKLAB_KEY=...          # statisk GTFS Regional-nyckel från Trafiklab
make all                          # ~25 min: kommuner, hållplatser, OSM, POI-kvalitet
npm test
```

Stegen var för sig, se `Makefile`:

| Steg | Skript | Resultat |
|---|---|---|
| Kommungränser | `extract_kommuner.py` | `data/kommuner.geojson` |
| Hållplatser | `build_index.py`, `export_web.py` | `data/places.json`, `web/places.json` |
| Adresser + POI | `extract_osm.py`, `build_osm.py` | `web/streets.json`, `data/pois_all.json` |
| Gallring | `poi_quality.py`, `gallra_poi.py` | `data/pois_kept.json`, `data/pois_gallrade.json`, `data/gallring.csv` |
| Kontroll | `poi_neighbourhood.py`, `overture_fetch.py`, `skolverket_match.py`, `match_overture.py`, `verify_poi.py` | `web/pois.json`, `data/poi_review.csv` |

Stora arbetsfiler (Sverige-PBF ~1 GB, GTFS-zip, nodindex) hamnar i `work/` och versioneras inte.
`overture_fetch.py` och `skolverket_match.py` kräver nätverksåtkomst till Overtures S3-bucket respektive `api.skolverket.se`.

## Datakällor och licenser

Se [DATA.md](DATA.md).
