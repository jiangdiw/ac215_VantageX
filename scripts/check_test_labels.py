"""Check that every test says what kind of test it is and what it does (run by CI in each component's lint job).

Rule (docs/testing.md): the first line of every test's description is
    <Type> test: <one sentence saying what the test does>.
where <Type> is Unit, Isolation, Integration, Integration (cross-component) or System, followed by a "Why:" line.
  - Python: the test function's docstring (functions named test*).
  - TypeScript (vitest, Playwright): the comment right above each it(...) / it.each(...) / test(...), either // lines or a /** */
    block, whose first line carries the label.

Usage:  python3 scripts/check_test_labels.py PATH [PATH ...]   (folders are searched for test_*.py, *.test.ts(x), *.spec.ts)
Exits 1 and lists every test without a label. Standard library only.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

LABEL = re.compile(r"^(Unit|Isolation|Integration|Integration \(cross-component\)|System) test: \S")
SKIP_DIRS = {".venv", "node_modules", ".next", "__pycache__"}
TS_TEST = re.compile(r"^\s*(it|test)(\.each\(.*?\))?(\.\w+)?\(")


def test_files(paths: list[str]) -> list[Path]:
    """All Python (test_*.py), vitest (*.test.ts, *.test.tsx) and Playwright (*.spec.ts) test files under the given files/folders, skipping dependencies."""
    found: list[Path] = []
    for p in map(Path, paths):
        candidates = [p] if p.is_file() else [*p.rglob("test_*.py"), *p.rglob("*.test.ts"), *p.rglob("*.test.tsx"),
                                               *p.rglob("*.spec.ts")]
        found += [f for f in candidates if not SKIP_DIRS & set(f.parts)]
    return sorted(set(found))


def python_problems(path: Path) -> list[str]:
    """Test functions in a Python file whose docstring is missing or does not start with a type label."""
    problems = []
    for node in ast.walk(ast.parse(path.read_text(), str(path))):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            first = (ast.get_docstring(node) or "").strip().splitlines()[:1]
            if not first or not LABEL.match(first[0]):
                problems.append(f"{path}:{node.lineno} {node.name}")
    return problems


def ts_comment_first_line(lines: list[str], i: int) -> str:
    """The first text line of the comment block directly above line i (// lines or a /** */ block); '' if none."""
    j = i - 1
    if j >= 0 and lines[j].strip().endswith("*/"):
        while j >= 0 and not lines[j].strip().startswith("/**"):
            j -= 1
        block = [ln.strip().lstrip("/*").strip() for ln in lines[j:i]]
        return next((b for b in block if b), "")
    start = j
    while start >= 0 and lines[start].strip().startswith("//"):
        start -= 1
    return lines[start + 1].strip()[2:].strip() if start + 1 < i else ""


def ts_problems(path: Path) -> list[str]:
    """vitest tests in a TypeScript file whose comment block is missing or does not start with a type label."""
    lines = path.read_text().splitlines()
    return [f"{path}:{i + 1} {line.strip()[:60]}" for i, line in enumerate(lines)
            if TS_TEST.match(line) and not LABEL.match(ts_comment_first_line(lines, i))]


def main(argv: list[str]) -> int:
    """Check every test file under argv and print the unlabeled tests; return the process exit code."""
    files = test_files(argv or ["."])
    problems = [p for f in files for p in (python_problems(f) if f.suffix == ".py" else ts_problems(f))]
    for p in problems:
        print(f"missing '<Type> test: ...' label: {p}")
    print(f"checked {len(files)} test files: {'OK' if not problems else f'{len(problems)} unlabeled tests'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
