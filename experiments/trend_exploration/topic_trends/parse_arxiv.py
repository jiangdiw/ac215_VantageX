"""Parse raw Atom XML into one flat table (one row per paper, latest version, deduplicated)."""
import xml.etree.ElementTree as ET, pandas as pd
from pathlib import Path

NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
rows = []
for f in sorted((Path(__file__).parent / "data" / "raw_arxiv").glob("*.xml")):
    for e in ET.parse(f).getroot().findall("a:entry", NS):
        rows.append({
            "id": e.findtext("a:id", namespaces=NS).rsplit("/", 1)[-1].split("v")[0],
            "published": e.findtext("a:published", namespaces=NS),
            "title": " ".join(e.findtext("a:title", namespaces=NS).split()),
            "abstract": " ".join(e.findtext("a:summary", namespaces=NS).split()),
            "primary": e.find("arxiv:primary_category", NS).get("term"),
            "categories": " ".join(c.get("term") for c in e.findall("a:category", NS)),
            "n_authors": len(e.findall("a:author", NS)),
        })
df = pd.DataFrame(rows).drop_duplicates("id")
df["published"] = pd.to_datetime(df.published, utc=True).dt.tz_localize(None)
df["week"] = df.published.dt.to_period("W-SUN").dt.start_time
df.to_parquet(Path(__file__).parent / "data" / "papers.parquet", index=False)
print(len(df), "papers;", df.week.nunique(), "weeks;", (df.primary == "cs.CL").mean().round(3), "primary cs.CL")
print(df.primary.value_counts().head(6).to_string())
