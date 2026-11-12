"""Weekly arXiv counts for one concept (GRPO) and the AI-category total, for a take-off backtest.

Uses only the arXiv API result count (opensearch:totalResults), never paper content.
Respects the arXiv API terms: one request every 3+ seconds, one connection.
"""
import csv, datetime as dt, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

START, END = dt.date(2024, 1, 1), dt.date(2025, 8, 31)  # Mondays-based weeks
CONCEPT = '(abs:GRPO OR ti:GRPO OR abs:"group relative policy optimization")'
TOTAL = '(cat:cs.CL OR cat:cs.LG OR cat:cs.AI OR cat:cs.CV)'
OUT = Path(__file__).with_name("weekly_counts.csv")


def count(query):
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({"search_query": query, "max_results": 1})
    req = urllib.request.Request(url, headers={"User-Agent": "ac215-trends-prototype"})
    for attempt in range(4):
        try:
            body = urllib.request.urlopen(req, timeout=60).read().decode()
            return int(re.search(r"<opensearch:totalResults[^>]*>(\d+)<", body).group(1))
        except Exception as e:
            print(f"retry {attempt + 1}: {e}", flush=True)
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"failed: {query}")


def main():
    done = set()
    if OUT.exists():
        done = {r["week_start"] for r in csv.DictReader(OUT.open())}
    new_file = not OUT.exists()
    with OUT.open("a", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["week_start", "concept", "total"])
        week = START
        while week <= END:
            if week.isoformat() not in done:
                end = week + dt.timedelta(days=6)
                rng = f"submittedDate:[{week:%Y%m%d}0000 TO {end:%Y%m%d}2359]"
                c = count(f"{CONCEPT} AND {rng}"); time.sleep(3.2)
                t = count(f"{TOTAL} AND {rng}"); time.sleep(3.2)
                w.writerow([week.isoformat(), c, t]); f.flush()
                print(week, c, t, flush=True)
            week += dt.timedelta(days=7)


if __name__ == "__main__":
    sys.exit(main())
