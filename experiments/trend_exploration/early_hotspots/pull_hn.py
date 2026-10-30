"""Hacker News stories with >= 10 points per day, 2023-07 .. 2025-06, via the public Algolia HN API.
Raw responses saved per day. Used as the 'tech crowd is talking about it' reference and as a term source.
Note: points are today's totals (HN scores settle within a day or two, so the bias is small)."""
import datetime as dt, json, time, urllib.parse, urllib.request
from pathlib import Path

START, END = dt.date(2023, 7, 1), dt.date(2025, 6, 30)
RAW = Path(__file__).parent / "data" / "raw_hn"
day = START
while day <= END:
    out = RAW / f"{day}.json"
    if not out.exists():
        t0 = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp())
        url = "https://hn.algolia.com/api/v1/search_by_date?" + urllib.parse.urlencode(
            {"tags": "story", "numericFilters": f"created_at_i>={t0},created_at_i<{t0 + 86400},points>=10", "hitsPerPage": 1000})
        for attempt in range(5):
            try:
                body = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ac215-trends-prototype"}), timeout=60).read()
                d = json.loads(body); break
            except Exception as e:
                print("retry", day, e, flush=True); time.sleep(10 * (attempt + 1))
        out.write_bytes(body)
        print(day, d["nbHits"], len(d["hits"]), flush=True)
        time.sleep(0.5)
    day += dt.timedelta(days=1)
print("done")
