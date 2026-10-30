"""Pull arXiv cs.LG paper metadata (title, abstract, dates, categories) week by week.

Raw Atom XML is saved unchanged per week. arXiv API terms: 1 request / 3 s, one connection.
Metadata is CC0; no PDFs are downloaded.
"""
import datetime as dt, re, time, urllib.parse, urllib.request
from pathlib import Path

START, END = dt.date(2023, 7, 3), dt.date(2025, 6, 30)
RAW = Path(__file__).parent / "data" / "raw_arxiv_cslg"
PAGE = 2000


def fetch(query, start):
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
        {"search_query": query, "start": start, "max_results": PAGE, "sortBy": "submittedDate", "sortOrder": "ascending"})
    req = urllib.request.Request(url, headers={"User-Agent": "ac215-trends-prototype"})
    for attempt in range(5):
        try:
            body = urllib.request.urlopen(req, timeout=120).read().decode()
            if "<opensearch:totalResults" in body:
                return body
        except Exception as e:
            print("retry", attempt + 1, e, flush=True)
        time.sleep(15 * (attempt + 1))
    raise RuntimeError(query)


week = START
while week <= END:
    out = RAW / f"{week}.p0.xml"
    if not out.exists():
        q = f"cat:cs.LG AND submittedDate:[{week:%Y%m%d}0000 TO {week + dt.timedelta(days=6):%Y%m%d}2359]"
        body = fetch(q, 0); time.sleep(3.2)
        total = int(re.search(r"<opensearch:totalResults[^>]*>(\d+)<", body).group(1))
        out.write_text(body)
        got = body.count("<entry>")
        page = 1
        while got < total and page * PAGE < total:
            b = fetch(q, page * PAGE); time.sleep(3.2)
            (RAW / f"{week}.p{page}.xml").write_text(b); got += b.count("<entry>"); page += 1
        print(week, "total", total, "got", got, flush=True)
    week += dt.timedelta(days=7)
