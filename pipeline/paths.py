"""Gemensamma sökvägar för datapipelinen.
  data/  – mellanresultat som är små nog att versionera (kommungränser, gallring, granskning)
  web/   – det som publiceras (places.json, pois.json, streets.json …)
  work/  – stora arbetsfiler som INTE versioneras (sweden.pbf, sl.zip, TSV-uttag, index)"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
WEB = ROOT / "web"
WORK = Path(os.environ.get("WORK", ROOT / "work"))
for _d in (DATA, WORK):
    _d.mkdir(exist_ok=True)
PBF = WORK / "sweden.pbf"
