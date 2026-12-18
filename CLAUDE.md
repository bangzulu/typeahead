# typeahead (platsuppslag) – sl.se-prototyp

> Tjänsten lever nu i navet. Det här repot är ursprunget; gör nyutveckling i navet om inget annat sägs.

- Platsuppslag för hela Stockholms län.
- Rangordning: hållplatser/stationer först, adresser och POI lägre.
- POI-basuppsättning: en vald lista OSM-taggar (sjukhus, skolor, museer, parker, hotell, köpcentrum, badplatser m.m.). Alla andra POI-kategorier hamnar i den valbara kategorin "Fler platser".
- Ortsangivelser: postort för adresser, kommun för hållplatser och POI. Behåll så.
- Data: GTFS hämtas från navets datarelease (`data.yml`, varje natt; full uppdatering på söndagar). Ingen egen Trafiklab-nyckel.
- Hosting: testbänk och API på Fly som `platsuppslag.fly.dev`. Mitt GitHub-namn ska inte synas i publika adresser, så ingen GitHub Pages.
- Secret: FLY.
