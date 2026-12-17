# Datapipeline för platsuppslaget. Kör från projektroten.
#   make install        Python-beroenden för pipelinen
#   make stops          hållplatser (GTFS från navets datarelease, ingen nyckel behövs)
#   make osm            adresser + POI ur Geofabrik-filen för Sverige
#   make poi-quality    gallring + kontroll mot Overture/Skolverket
#   make all            allt ovan i rätt ordning
#   make test / serve   kör testsviten / startar servern på :8080
PY ?= python3
P = pipeline

.PHONY: install all stops osm kommuner poi-quality test serve clean-work

install:
	$(PY) -m pip install -r $(P)/requirements.txt

work/sweden.pbf:
	mkdir -p work
	curl -L -C - -o work/sweden.pbf https://download.geofabrik.de/europe/sweden-latest.osm.pbf

kommuner: work/sweden.pbf                # ~1,5 min
	$(PY) $(P)/extract_kommuner.py

stops: data/kommuner.geojson
	mkdir -p work
	curl -fsSL -o work/sl.zip https://github.com/bangzulu/navet/releases/latest/download/gtfs.zip
	$(PY) $(P)/build_index.py --gtfs work/sl.zip
	$(PY) $(P)/export_web.py

work/adr.tsv work/poi.tsv: work/sweden.pbf   # ~6 min
	$(PY) $(P)/extract_osm.py

osm: work/adr.tsv data/places.json
	$(PY) $(P)/build_osm.py

poi-quality: data/pois_all.json          # ~15 min totalt (två pass över PBF-filen)
	$(PY) $(P)/poi_quality.py
	$(PY) $(P)/gallra_poi.py
	$(PY) $(P)/poi_neighbourhood.py
	$(PY) $(P)/overture_fetch.py         # kräver åtkomst till Overtures S3-bucket
	$(PY) $(P)/skolverket_match.py       # kräver åtkomst till api.skolverket.se
	$(PY) $(P)/match_overture.py
	$(PY) $(P)/verify_poi.py

all: kommuner stops osm poi-quality

test:
	npm test

serve:
	npm start

clean-work:
	rm -f work/*.idx
