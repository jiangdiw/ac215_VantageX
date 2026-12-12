#!/usr/bin/env python3
"""List the functions that the tests did not fully run, from a coverage.py JSON report (MS5: document untested code).

Usage (from the component folder, after `coverage run ...`):

    coverage json -o coverage.json
    python3 ../../scripts/untested_functions.py coverage.json

Prints a Markdown table: one row per function that has at least one line the tests never executed, with the
number of missed lines and where they are. Lines outside any function (module level) are listed separately.
Uses only the standard library. Always exits 0: the pass/fail decision is `coverage report --fail-under`.
"""
import argparse
import ast
import json
import sys
from pathlib import Path


def function_spans(source):
    """Return [(first_line, last_line, qualified_name)] for every function and method in the source text."""
    spans = []

    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + child.name
                spans.append((child.lineno, child.end_lineno, name))
                visit(child, name + ".")
            elif isinstance(child, ast.ClassDef):
                visit(child, prefix + child.name + ".")
            else:
                visit(child, prefix)

    visit(ast.parse(source), "")
    return spans


def innermost(spans, line):
    """The smallest function span that contains `line`, or None for module-level code."""
    best = None
    for first, last, name in spans:
        if first <= line <= last and (best is None or last - first < best[1] - best[0]):
            best = (first, last, name)
    return best


def ranges(lines):
    """[3, 4, 5, 9] -> '3-5, 9'"""
    out, start, prev = [], None, None
    for n in sorted(lines):
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append((start, prev))
            start = prev = n
    if start is not None:
        out.append((start, prev))
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def analyse(report, root):
    """Return (rows, module_level) built from the coverage JSON `report`; paths are read relative to `root`."""
    rows, module_level = [], []
    for path in sorted(report["files"]):
        data = report["files"][path]
        missing = set(data["missing_lines"])
        if not missing:
            continue
        executed = set(data["executed_lines"])
        spans = function_spans((root / path).read_text(encoding="utf-8"))
        per_function = {}
        loose = []
        for line in missing:
            span = innermost(spans, line)
            if span is None:
                loose.append(line)
            else:
                per_function.setdefault(span, []).append(line)
        for (first, last, name), lines in sorted(per_function.items()):
            statements = {n for n in executed | missing if first <= n <= last}
            rows.append((path, name, len(lines), len(statements), lines))
        if loose:
            module_level.append((path, loose))
    return rows, module_level


def render(rows, module_level):
    if not rows and not module_level:
        return "All measured code was executed by the tests.\n"
    out = []
    if rows:
        out += ["| File | Function | Lines not run | Where |", "|---|---|---|---|"]
        for path, name, missed, total, lines in rows:
            label = f"{missed} of {total}" + (" (never called)" if missed == total else "")
            out.append(f"| `{path}` | `{name}` | {label} | {ranges(lines)} |")
    if module_level:
        out += ["", "Module-level lines not run:", ""]
        out += [f"- `{path}`: {ranges(lines)}" for path, lines in module_level]
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("report", help="coverage.json written by `coverage json`")
    parser.add_argument("--root", default=".", help="folder the report's file paths are relative to")
    args = parser.parse_args(argv)
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    sys.stdout.write(render(*analyse(report, Path(args.root))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
