"""Weekly counts of new GitHub repos mentioning each concept (search API via the gh CLI, counts only).

Note: search sees repos as they are today (current README, deleted repos missing), so this
is a survivorship-biased view of what was created in each week.
"""
import csv, datetime as dt, json, subprocess, time
from pathlib import Path

START, END = dt.date(2024, 12, 2), dt.date(2025, 4, 28)
FIELDS = "in:name,description,readme"
QUERIES = {
    "grpo": f"GRPO {FIELDS}",
    "r1": f'"deepseek-r1" {FIELDS}',
    "reasoning_rl": f'reasoning "reinforcement learning" {FIELDS}',
    "total": f"llm {FIELDS}",
}
OUT = Path(__file__).with_name("github_weekly.csv")


def count(q):
    for attempt in range(4):
        r = subprocess.run(["gh", "api", "-X", "GET", "search/repositories", "-f", f"q={q}", "-f", "per_page=1"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            d = json.loads(r.stdout)
            return d["total_count"], d["incomplete_results"]
        print("retry", attempt + 1, r.stderr.strip()[:200], flush=True)
        time.sleep(30 * (attempt + 1))
    raise RuntimeError(q)


with OUT.open("w", newline="") as f:
    w = csv.writer(f); w.writerow(["week_start", *QUERIES, "any_incomplete"])
    week = START
    while week <= END:
        rng = f"created:{week}..{week + dt.timedelta(days=6)}"
        vals, inc = [], False
        for q in QUERIES.values():
            c, i = count(f"{q} {rng}"); vals.append(c); inc |= i
            time.sleep(2.2)  # stay under 30 search requests / minute
        w.writerow([week, *vals, inc]); f.flush(); print(week, *vals, inc, flush=True)
        week += dt.timedelta(days=7)
