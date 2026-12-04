"""Generate docs/test_catalog.md: every test in the repo, where it is, its type and what it does.

The catalog is built from the tests themselves: the first line of each test's docstring (Python) or comment
(vitest) reads "<Type> test: <one sentence>" (rule and check: scripts/check_test_labels.py). So the catalog
cannot drift from the code as long as it is regenerated, and CI checks that it is.

Usage (from the repo root, standard library only):
    python3 scripts/test_catalog.py           # rewrite docs/test_catalog.md
    python3 scripts/test_catalog.py --check   # exit 1 if docs/test_catalog.md is out of date (CI)
"""
from __future__ import annotations

import ast
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_test_labels import LABEL, SKIP_DIRS, TS_TEST  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "test_catalog.md"
TYPES = ["Unit", "Isolation", "Integration", "Integration (cross-component)", "System"]

# (component, folder or file pattern relative to the repo root, command that runs its tests). First match wins.
COMPONENTS = [
    ("Cross-component", ["tests/cross_component/*.py", "src/frontend/src/cross-component/**/*.test.ts*"], "make test-cross"),
    ("ML API", ["src/api/tests/test_*.py"], "make test-api"),
    ("Trend API", ["src/trend_api/tests/test_*.py"], "make test-trend-api"),
    ("Trend model", ["src/trends/tests/test_*.py"], "make test-trends"),
    ("Collector", ["src/collect/tests/test_*.py"], "make test-collect"),
    ("Crawler", ["src/crawl/tests/test_*.py"], "make test-crawl"),
    ("Ingest / retrieve", ["tests/test_*.py"], "make test-ingest-retrieve"),
    ("Frontend", ["src/frontend/src/**/*.test.ts", "src/frontend/src/**/*.test.tsx"], "make frontend-test"),
    ("End-to-end (browser)", ["src/frontend/e2e/*.spec.ts"], "make test-e2e"),
]


@dataclass
class Test:
    """One test: its file, line, name, type label and the one-sentence description after the label."""

    file: str
    line: int
    name: str
    kind: str
    summary: str


def label_of(first_line: str) -> tuple[str, str]:
    """Split "<Type> test: <sentence> ..." into (type, first sentence, capitalized); ("?", text) without a label."""
    m = LABEL.match(first_line)
    if not m:
        return "?", first_line
    text = first_line[m.end() - 1:].strip()
    sentence = re.split(r"(?<=[.!?])\s+(?=[A-Z/`\"'(])", text, maxsplit=1)[0]
    return m.group(1), sentence[:1].upper() + sentence[1:]


def first_paragraph(lines: list[str]) -> str:
    """The label line plus its continuation lines, up to the first blank line or "Why:"/"Input:"-style line."""
    out: list[str] = []
    for line in lines:
        if not line or re.match(r"^(Why|Input|Setup|Checks|Expects|Expected):", line):
            break
        out.append(line)
    return " ".join(out)


def python_tests(path: Path) -> list[Test]:
    """Tests in a Python file (functions named test*), with the label read from the docstring."""
    tests = []
    for node in ast.walk(ast.parse(path.read_text(), str(path))):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            doc = [ln.strip() for ln in (ast.get_docstring(node) or "").splitlines()]
            kind, summary = label_of(first_paragraph(doc))
            tests.append(Test(str(path.relative_to(ROOT)), node.lineno, node.name, kind, summary))
    return sorted(tests, key=lambda t: t.line)


def ts_comment(lines: list[str], i: int) -> list[str]:
    """Text lines of the comment block directly above line i (// lines or a /** */ block), markers removed."""
    j = i - 1
    if j >= 0 and lines[j].strip().endswith("*/"):
        start = j
        while start >= 0 and not lines[start].strip().startswith("/**"):
            start -= 1
        return [ln.strip().lstrip("/*").rstrip("*/").strip() for ln in lines[start:i]]
    start = j
    while start >= 0 and lines[start].strip().startswith("//"):
        start -= 1
    return [ln.strip()[2:].strip() for ln in lines[start + 1:i]]


def ts_title(lines: list[str], i: int) -> str:
    """The test's title string: it("title", ...) on line i, or for it.each([...])("title", ...) the string after the
    table, which may close a few lines further down."""
    if re.match(r"^\s*(it|test)\.each\(", lines[i]):
        m = re.search(r"""\]\s*\)\s*\(\s*(["'`])(.*?)\1""", "\n".join(lines[i:i + 30]))
    else:
        m = re.search(r"""^\s*(?:it|test)(?:\.\w+)?\(\s*(["'`])(.*?)\1""", lines[i])
    return m.group(2) if m else lines[i].strip()[:60]


def ts_tests(path: Path) -> list[Test]:
    """vitest tests in a TypeScript file (it/test/it.each calls), with the label read from the comment above."""
    lines = path.read_text().splitlines()
    tests = []
    for i, line in enumerate(lines):
        if TS_TEST.match(line):
            title = ts_title(lines, i)
            comment = [c for c in ts_comment(lines, i)]
            while comment and not comment[0]:
                comment.pop(0)
            kind, summary = label_of(first_paragraph(comment))
            tests.append(Test(str(path.relative_to(ROOT)), i + 1, title, kind, summary))
    return tests


def collect() -> dict[str, list[Test]]:
    """All tests in the repo, grouped by component (order of COMPONENTS); each file belongs to one component."""
    seen: set[Path] = set()
    groups: dict[str, list[Test]] = {}
    for component, patterns, _ in COMPONENTS:
        files = sorted({f for p in patterns for f in ROOT.glob(p)} - seen)
        files = [f for f in files if not SKIP_DIRS & set(f.parts)]
        seen.update(files)
        groups[component] = [t for f in files for t in (python_tests(f) if f.suffix == ".py" else ts_tests(f))]
    return groups


def cell(text: str) -> str:
    """Make text safe for one markdown table cell (no pipes, no line breaks)."""
    return text.replace("|", "\\|").replace("\n", " ")


def render(groups: dict[str, list[Test]]) -> str:
    """The whole catalog as markdown: summary by component and type, then one table per file."""
    total = sum(len(ts) for ts in groups.values())
    out = ["# Test catalog", "",
           "<!-- Generated by scripts/test_catalog.py from the tests' own docstrings/comments. Do not edit by hand: -->",
           "<!-- run `python3 scripts/test_catalog.py` (or `make test-catalog`) after adding or changing tests.   -->", "",
           f"Every test in the repository ({total} test functions), where it lives and what kind of test it is. Test types and the "
           "testing strategy are explained in [testing.md](testing.md). A parametrized test (`@pytest.mark.parametrize`, "
           "`it.each`) is listed once.", "",
           "## Summary", "",
           "| Component | " + " | ".join(TYPES) + " | Total | Run with |",
           "|---|" + "---|" * len(TYPES) + "---|---|"]
    totals: Counter = Counter()
    for component, _, command in COMPONENTS:
        counts = Counter(t.kind for t in groups[component])
        totals.update(counts)
        row = [str(counts[k]) if counts[k] else "—" for k in TYPES]
        out.append(f"| [{component}](#{anchor(component)}) | " + " | ".join(row) + f" | {len(groups[component])} | `{command}` |")
    out.append("| **All** | " + " | ".join(f"**{totals[k]}**" for k in TYPES) + f" | **{total}** | |")
    out.append("")
    for component, _, command in COMPONENTS:
        tests = groups[component]
        out += [f"## {component}", "", f"{len(tests)} tests. Run: `{command}`.", ""]
        for file in sorted({t.file for t in tests}):
            out += [f"### `{file}`", "", "| Test | Type | What it does |", "|---|---|---|"]
            for t in (t for t in tests if t.file == file):
                out.append(f"| [`{cell(t.name)}`](../{file}#L{t.line}) | {t.kind} | {cell(t.summary)} |")
            out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def anchor(heading: str) -> str:
    """GitHub's anchor for a markdown heading (lower case, spaces to dashes, punctuation dropped)."""
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


def main(argv: list[str]) -> int:
    """Write the catalog, or with --check compare it to the file on disk; return the process exit code."""
    text = render(collect())
    if "--check" in argv:
        if not OUT.exists() or OUT.read_text() != text:
            print("docs/test_catalog.md is out of date: run `python3 scripts/test_catalog.py` and commit the result.")
            return 1
        print("docs/test_catalog.md is up to date.")
        return 0
    OUT.write_text(text)
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
