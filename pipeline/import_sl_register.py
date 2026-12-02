"""Läser SL:s hållplatsregister (SQL-exporter i fast kolumnbredd) och skriver data/sl_register.json.

  python pipeline/import_sl_register.py alla_sites.rpt synonymer.rpt

alla_sites.rpt  – alla siter (Gid, Number, Name, Abbreviation, PublicNote, koordinater, giltighet).
                  Synonymerna finns också med som egna rader (Number >= 1 000 000) och hoppas över här.
synonymer.rpt   – siter med synonymer. Synonymens gid 909100100X00NNNN hör till siten NNNN.

Utdata: [{number, name, abbr, note, lat, lon, from, upto, synonyms: [...]}], sorterat på nummer.
build_index.py använder registret för hållplatsernas namn och alias.
"""
import json
import re
import sys
from collections import defaultdict

from paths import DATA


def parse(path):
    lines = open(path, encoding="utf-8-sig").read().splitlines()
    head, dash = lines[0], lines[1]
    spans = [(m.start(), m.end()) for m in re.finditer(r"-+", dash)]
    cols = [head[a:b].strip() for a, b in spans]
    out = []
    for line in lines[2:]:
        if line.startswith("("):
            break
        if not line.strip():
            continue
        r = {c: (line[a:b + 1] if i < len(spans) - 1 else line[a:]).strip()
             for i, (c, (a, b)) in enumerate(zip(cols, spans))}
        out.append({k.lower(): (None if v == "NULL" else v) for k, v in r.items()})
    return out


def num(v):
    return round(float(v), 6) if v else None


def main(sites_path, syn_path):
    syn = defaultdict(list)
    for r in parse(syn_path):
        gid = int(r["gid"])
        if (gid // 1_000_000) % 1000:          # 0 = siten själv, 1..n = synonymer
            syn[gid % 1_000_000].append(r["name"])
    out = []
    for r in parse(sites_path):
        n = int(r["number"])
        if n >= 1_000_000:                     # synonymrad
            continue
        out.append({
            "number": n, "name": r["name"], "abbr": r["abbreviation"], "note": r["publicnote"],
            "lat": num(r["centroidnorthingcoordinate"]), "lon": num(r["centroideastingcoordinate"]),
            "from": (r["existsfromdate"] or "")[:10] or None, "upto": (r["existsuptodate"] or "")[:10] or None,
            "synonyms": syn.get(n, []),
        })
    out.sort(key=lambda x: x["number"])
    missing = set(syn) - {x["number"] for x in out}
    if len(out) < 5000:
        sys.exit(f"bara {len(out)} siter – fel fil?")
    with open(DATA / "sl_register.json", "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in out) + "\n]\n")
    print(f"{len(out)} siter, {sum(1 for x in out if x['synonyms'])} med synonymer"
          + (f", {len(missing)} synonymer utan site: {sorted(missing)}" if missing else ""))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
