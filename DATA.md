# Datakällor och licenser

| Data | Källa | Licens | Används till |
|---|---|---|---|
| Hållplatser, trafikslag, avgångar, byten | SL via Trafiklab, GTFS Regional (statisk), hämtad från navets datarelease (bangzulu/navet) | CC0 1.0 (Trafiklabs GTFS-dataset; kontrollera aktuella villkor på trafiklab.se) | `web/places.json` |
| Hållplatsnamn och synonymer | SL:s hållplatsregister, export av siter och synonymer (`data/sl_register.json`, importeras med `import_sl_register.py`) | SL internt | visningsnamn och alias i `web/places.json` |
| Stopområden per site, hållplatser utan avgångar | SL:s hållplatsregister, Transport-API `/v1/sites` (öppet, via Trafiklab) | SL:s villkor för öppna data (kontrollera på trafiklab.se) | koppling site–stopområde, kompletterande hållplatser |
| Adresser och platser (POI) | © OpenStreetMap-bidragsgivare, via Geofabrik | ODbL 1.0 | `web/streets.json`, `web/pois.json` |
| Kommungränser | © OpenStreetMap-bidragsgivare | ODbL 1.0 | kommun på hållplatser, ort som reserv |
| Kontroll av POI | Overture Maps Foundation, places-temat | CDLA-Permissive-2.0 (källorna i Overture kan ha egna villkor) | bara för att avgöra om en gallrad POI ska räddas, inga Overture-poster publiceras i `web/` |
| Kontroll av skolor | Skolverket, skolenhetsregistret | öppna data från Skolverket | bara för att avgöra om en gallrad skola ska räddas |

## Krav som följer av licenserna

- `web/streets.json` och `web/pois.json` är härledda databaser från OpenStreetMap och omfattas av **ODbL**:
  ange "© OpenStreetMap-bidragsgivare" (görs i testbänkens sidhuvud) och dela vidare under ODbL om filerna sprids.
- `data/overture_match_all.json` innehåller namn på matchade Overture-platser. Den behövs bara för att kunna återskapa gallringen.
- Repot behöver ingen Trafiklab-nyckel längre: GTFS hämtas från navets datarelease. Nycklar ska aldrig ligga i repot.

## Kända begränsningar

- OSM saknar en del adresser (cirka 217 000 husnummer i länet). Lantmäteriets belägenhetsadresser vore komplett men kräver ansökan.
- POI-gallringen är sannolikhetsbaserad. Se `data/poi_review.csv` för varje gallrad eller räddad plats och varför.
- Rena förskolor kunde inte kontrolleras mot någon officiell källa (de finns inte i Skolverkets skolenhetsregister).
