"""Weekly arXiv counts for R1 and reasoning-RL, same window as the HF pull (count only, 1 request / 3 s)."""
import csv, datetime as dt, time
from pathlib import Path
from count_weekly import count

START, END = dt.date(2024, 12, 2), dt.date(2025, 4, 28)
AI = "(cat:cs.CL OR cat:cs.LG OR cat:cs.AI OR cat:cs.CV)"
QUERIES = {
    "r1": '(abs:"DeepSeek-R1" OR ti:"DeepSeek-R1" OR abs:"DeepSeek R1")',
    "reasoning_rl": f'(abs:"reinforcement learning" AND abs:reasoning AND {AI})',
}
OUT = Path(__file__).with_name("weekly_concepts.csv")
with OUT.open("w", newline="") as f:
    w = csv.writer(f); w.writerow(["week_start", *QUERIES])
    week = START
    while week <= END:
        rng = f"submittedDate:[{week:%Y%m%d}0000 TO {week + dt.timedelta(days=6):%Y%m%d}2359]"
        row = [week.isoformat()]
        for q in QUERIES.values():
            row.append(count(f"{q} AND {rng}")); time.sleep(3.2)
        w.writerow(row); f.flush(); print(*row, flush=True)
        week += dt.timedelta(days=7)
