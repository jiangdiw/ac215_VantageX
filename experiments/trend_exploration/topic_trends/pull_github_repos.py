"""New AI-related GitHub repos per day (name, description, topics, created_at) via the search API (gh CLI, one token).

Broad AI filter only (llm / "language model" / nlp in name or description); no trend keywords.
Raw API pages are saved unchanged. Stays under the 30 search requests / minute limit.
Caveat: search returns repos as they are today (current description; deleted repos missing).
"""
import datetime as dt, json, subprocess, time
from pathlib import Path

START, END = dt.date(2024, 9, 2), dt.date(2025, 4, 30)
RAW = Path(__file__).parent / "data" / "raw_github"
Q = 'llm OR "language model" OR nlp in:name,description created:{day}'


def search(q, page):
    for attempt in range(5):
        r = subprocess.run(["gh", "api", "-X", "GET", "search/repositories", "-f", f"q={q}", "-f", "per_page=100",
                            "-f", f"page={page}", "-f", "sort=updated"], capture_output=True, text=True)
        if r.returncode == 0:
            return json.loads(r.stdout)
        print("retry", attempt + 1, r.stderr.strip()[:150], flush=True)
        time.sleep(30 * (attempt + 1))
    raise RuntimeError(q)


day = START
while day <= END:
    if not (RAW / f"{day}.p1.json").exists():
        q = Q.format(day=day)
        first = search(q, 1); time.sleep(2.2)
        (RAW / f"{day}.p1.json").write_text(json.dumps(first))
        total, got, page = first["total_count"], len(first["items"]), 2
        while got < min(total, 1000):
            d = search(q, page); time.sleep(2.2)
            (RAW / f"{day}.p{page}.json").write_text(json.dumps(d))
            if not d["items"]:
                break
            got += len(d["items"]); page += 1
        print(day, "total", total, "got", got, "incomplete", first["incomplete_results"], flush=True)
    day += dt.timedelta(days=1)
print("done")
