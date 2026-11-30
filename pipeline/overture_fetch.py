"""Steg 3a: hämtar Overture Maps-platser i Stockholms län -> work/overture_sthlm.tsv.
Läser bara de radgrupper i Parquet-filerna som täcker länet, via HTTP Range-anrop (ingen AWS-klient behövs).
Kräver nätverksåtkomst till overturemaps-us-west-2.s3.us-west-2.amazonaws.com.

  pip install pyarrow requests
  python overture_fetch.py [release]      # t.ex. 2026-11-18.0, annars senaste
"""
import csv, io, re, sys, time
import pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq, requests
from paths import WORK

BASE = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
BB = (16.9, 58.6, 19.8, 60.4)  # xmin ymin xmax ymax
S = requests.Session()


class RangeFile(io.RawIOBase):
    def __init__(s, url, size): s.url, s.size, s.pos = url, size, 0
    def seekable(s): return True
    def readable(s): return True
    def tell(s): return s.pos
    def seek(s, o, w=0):
        s.pos = o if w == 0 else s.pos + o if w == 1 else s.size + o
        return s.pos
    def readinto(s, b):
        n = min(len(b), s.size - s.pos)
        if n <= 0: return 0
        r = S.get(s.url, headers={"Range": f"bytes={s.pos}-{s.pos + n - 1}"}, timeout=60)
        r.raise_for_status()
        b[:len(r.content)] = r.content
        s.pos += len(r.content)
        return len(r.content)


def listing(prefix):
    x = S.get(BASE, params={"list-type": "2", "prefix": prefix, "delimiter": "/"}, timeout=30).text
    return x


release = sys.argv[1] if len(sys.argv) > 1 else sorted(re.findall(r"<Prefix>release/([^/<]+)/</Prefix>", listing("release/")))[-1]
x = listing(f"release/{release}/theme=places/type=place/")
files = re.findall(r"<Key>([^<]+\.parquet)</Key>.*?<Size>(\d+)</Size>", x)
print(f"Overture {release}: {len(files)} filer")
rows = []
for key, size in files:
    f = pq.ParquetFile(io.BufferedReader(RangeFile(BASE + key, int(size)), buffer_size=1 << 20))
    md = f.metadata
    names = [md.schema.column(i).path for i in range(md.num_columns)]
    ix = {n: names.index(n) for n in ("bbox.xmin", "bbox.ymin", "bbox.xmax", "bbox.ymax")}
    hits = []
    for rg in range(md.num_row_groups):
        st = {k: md.row_group(rg).column(i).statistics for k, i in ix.items()}
        if st["bbox.xmax"].max < BB[0] or st["bbox.xmin"].min > BB[2] or st["bbox.ymax"].max < BB[1] or st["bbox.ymin"].min > BB[3]:
            continue
        hits.append(rg)
    if not hits:
        continue
    want = [c for c in ("names", "confidence", "bbox", "operating_status", "sources") if c in f.schema_arrow.names]
    for rg in hits:
        t = f.read_row_group(rg, columns=want)
        b = t.column("bbox")
        x0, y0 = pc.struct_field(b, "xmin"), pc.struct_field(b, "ymin")
        m = pc.and_(pc.and_(pc.greater_equal(x0, BB[0]), pc.less_equal(x0, BB[2])), pc.and_(pc.greater_equal(y0, BB[1]), pc.less_equal(y0, BB[3])))
        rows += t.filter(m).to_pylist()
    print(f"  {key.split('/')[-1][:10]}: {len(hits)} radgrupper, totalt {len(rows)} platser", flush=True)

with open(WORK / "overture_sthlm.tsv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh, delimiter="\t")
    w.writerow(["name", "lat", "lon", "confidence", "status", "datasets", "updated"])
    for r in rows:
        n = (r.get("names") or {}).get("primary")
        if not n:
            continue
        src = [s for s in (r.get("sources") or []) if s["dataset"] != "Overture"]
        bb = r["bbox"]
        w.writerow([n.replace("\t", " "), round((bb["ymin"] + bb["ymax"]) / 2, 6), round((bb["xmin"] + bb["xmax"]) / 2, 6),
                    round(r.get("confidence") or 0, 3), r.get("operating_status") or "", ",".join(sorted({s["dataset"] for s in src})),
                    max((s["update_time"] or "")[:10] for s in src) if src else ""])
print("Skrev work/overture_sthlm.tsv")
