"""Generate a small SYNTHETIC post file (fake authors, fake text) so the pipeline runs without crawling X.

Usage: python3 scripts/make_sample_data.py   ->  data/sample/sample_posts.jsonl
Real data comes from the Apify crawl later; this file is only for development and demos.
"""
import json
import random
from datetime import datetime, timedelta, timezone

random.seed(215)

AUTHORS = {  # handle -> (followers, typical engagement scale)
    "sample_researcher_a": (4200, 40),
    "sample_researcher_b": (18500, 160),
    "sample_researcher_c": (1300, 12),
    "sample_researcher_d": (72000, 600),
}
TOPICS = ["LLM-as-judge reliability", "retrieval-augmented generation", "eval benchmarks",
          "fine-tuning small models", "agent tool use", "prompt sensitivity"]
FORMATS = {  # name -> (template, engagement multiplier, has_media)
    "data": ("We measured {t}: judges disagreed with humans on 3 of 8 tasks. Chart below.", 2.2, True),
    "hot_take": ("Hot take: most people misunderstand {t}. Stop treating it as solved.", 1.0, False),
    "story": ("I spent three months on {t} and here is what I wish I had known on day one.", 0.7, False),
    "question": ("Poll: what is the biggest unsolved problem in {t}?", 0.9, False),
    "thread": ("5 lessons from our latest work on {t} (thread).", 1.5, False),
}


def post(i, author, t, text, scale, mult, media, **flags):
    noise = random.lognormvariate(0, 0.45)
    likes = int(scale * mult * noise)
    rec = {"id": f"s{i:04d}", "author": author, "author_followers": AUTHORS[author][0],
           "created_at": t.isoformat(), "text": text, "lang": "en", "likes": likes,
           "reposts": int(likes * 0.12), "replies": int(likes * 0.05), "quotes": int(likes * 0.03),
           "has_media": media, "is_quote": False, "is_retweet": False, "is_reply": False,
           "synthetic": True}
    rec.update(flags)
    return rec


rows, n = [], 0
start = datetime(2026, 8, 15, 14, 0, tzinfo=timezone.utc)
for author, (_, scale) in AUTHORS.items():
    for j in range(14):
        n += 1
        t = start + timedelta(days=2.5 * j + random.random(), hours=random.randint(-3, 5))
        fmt = random.choice(list(FORMATS))
        template, mult, media = FORMATS[fmt]
        topic = TOPICS[(j + len(author)) % len(TOPICS)]
        rows.append(post(n, author, t, template.format(t=topic) + f" (week {j + 1} notes from lab {author[-1].upper()})", scale, mult, media,
                         is_quote=(j % 7 == 6)))

# A few rows the cleaning step must drop (shows up in the cleaning stats)
t0 = datetime(2026, 9, 10, 9, 0, tzinfo=timezone.utc)
rows.append(post(900, "sample_researcher_a", t0, "RT @someone: great paper on evals", 40, 1, False, is_retweet=True))
rows.append(post(901, "sample_researcher_b", t0, "@friend agreed, see my earlier point", 160, 1, False, is_reply=True))
rows.append(post(902, "sample_researcher_c", t0, "Una opinión sobre la evaluación de modelos", 12, 1, False, lang="es"))
dup = dict(rows[0]); dup["id"] = "s0903"
rows.append(dup)  # same text, different id

rows.sort(key=lambda r: r["created_at"])
with open("data/sample/sample_posts.jsonl", "w", encoding="utf-8") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")
print(f"wrote {len(rows)} rows")
