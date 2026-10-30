"""Pull HF Daily Papers per day (public API), saving each day's raw JSON unchanged."""
import datetime as dt, json, time, urllib.request
from pathlib import Path

START, END = dt.date(2024, 12, 1), dt.date(2025, 4, 30)
OUT = Path(__file__).with_name("hf_raw")

day = START
while day <= END:
    f = OUT / f"{day}.json"
    if not f.exists():
        req = urllib.request.Request(f"https://huggingface.co/api/daily_papers?date={day}",
                                     headers={"User-Agent": "ac215-trends-prototype"})
        for attempt in range(4):
            try:
                body = urllib.request.urlopen(req, timeout=60).read(); json.loads(body); break
            except Exception as e:
                print("retry", day, e, flush=True); time.sleep(5 * (attempt + 1))
        f.write_bytes(body)
        print(day, len(json.loads(body)), flush=True)
        time.sleep(1.0)
    day += dt.timedelta(days=1)
