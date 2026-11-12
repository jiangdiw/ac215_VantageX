"""Sample 100 new AI repos and check which text sources exist (README, description, dependency file, code files).
Uses the git trees API (1 request/repo) - reads file names only, not contents."""
import glob, json, random, subprocess, sys
from collections import Counter

items = {}
for f in sorted(glob.glob("data/raw_github/*.json")):
    for it in json.load(open(f))["items"]:
        items[it["full_name"]] = it
random.seed(7)
sample = random.sample(sorted(items), 100)
DEPS = {"requirements.txt", "pyproject.toml", "setup.py", "package.json", "environment.yml", "Pipfile", "go.mod", "Cargo.toml"}
CODE = (".py", ".ipynb", ".js", ".ts", ".java", ".go", ".rs", ".cpp", ".c")
c = Counter(); n_ok = 0
for name in sample:
    it = items[name]
    r = subprocess.run(["gh", "api", f"repos/{name}/git/trees/{it['default_branch']}?recursive=1"], capture_output=True, text=True)
    if r.returncode != 0:
        c["unreachable (deleted/empty)"] += 1; continue
    n_ok += 1
    paths = [t["path"] for t in json.loads(r.stdout).get("tree", []) if t["type"] == "blob"]
    base = {p.rsplit("/", 1)[-1] for p in paths}
    has_readme = any(b.lower().startswith("readme") for b in base)
    has_desc = bool((it.get("description") or "").strip())
    has_deps = bool(base & DEPS)
    has_code = any(p.endswith(CODE) for p in paths)
    c["README"] += has_readme; c["description"] += has_desc; c["dependency file"] += has_deps; c["code files"] += has_code
    c["README or description"] += has_readme or has_desc
    c["no README and no description"] += not (has_readme or has_desc)
    c["  ...but has code files"] += (not (has_readme or has_desc)) and has_code
    c["nothing useful (no README/desc/deps/code)"] += not (has_readme or has_desc or has_deps or has_code)
print(f"sampled 100, reachable {n_ok}")
for k in ["README", "description", "dependency file", "code files", "README or description", "no README and no description",
          "  ...but has code files", "nothing useful (no README/desc/deps/code)", "unreachable (deleted/empty)"]:
    print(f"{k:45s} {c[k]:3d}")
