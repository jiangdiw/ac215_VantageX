#!/usr/bin/env node
// Lists the functions the tests never called, from vitest's Istanbul-format coverage-final.json (MS5: document
// untested code). Usage, from src/frontend after `npm run test:coverage`:
//   node ../../scripts/untested_functions.mjs coverage/coverage-final.json
// Prints a Markdown table. Always exits 0: the pass/fail decision is the line threshold in vitest.config.ts.
import { readFileSync } from "node:fs";
import path from "node:path";

export function untestedFunctions(report, root) {
  const rows = [];
  for (const file of Object.keys(report).sort()) {
    const { fnMap, f } = report[file];
    for (const id of Object.keys(fnMap)) {
      if (f[id] === 0) {
        const fn = fnMap[id];
        rows.push({ file: path.relative(root, file), name: fn.name, line: fn.loc.start.line });
      }
    }
  }
  return rows.sort((a, b) => a.file.localeCompare(b.file) || a.line - b.line);
}

export function render(rows) {
  if (rows.length === 0) return "Every function was called by the tests.\n";
  const lines = ["| File | Function | Line |", "|---|---|---|"];
  for (const r of rows) lines.push(`| \`${r.file}\` | \`${r.name}\` | ${r.line} |`);
  return lines.join("\n") + "\n";
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) {
  const report = JSON.parse(readFileSync(process.argv[2] ?? "coverage/coverage-final.json", "utf8"));
  process.stdout.write(render(untestedFunctions(report, process.cwd())));
}
