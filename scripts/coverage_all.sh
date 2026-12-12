#!/usr/bin/env bash
# Local copy of the coverage step of every CI workflow: same commands, same folders, same 70 % rule (MS5).
# Run from anywhere:  bash scripts/coverage_all.sh        (needs uv, Node 22 and `npm ci` in src/frontend)
# Outputs go to $COVERAGE_OUT (default: <tmp>/vantagex-coverage), never into the repo:
#   <component>.txt            coverage table with the missing line numbers
#   <component>.untested.md    functions the tests did not fully run (scripts/untested_functions.py)
#   frontend.untested.md       functions no frontend test called
# Prints one summary table at the end. Exit status 1 if any component is below the threshold or its tests fail.
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${COVERAGE_OUT:-${TMPDIR:-/tmp}/vantagex-coverage}
THRESHOLD=70
mkdir -p "$OUT"
SUMMARY=()
FAILED=0

# py <name> <folder> <coverage source> <omit> <uv args> <module and arguments that run the tests...>
py() {
  local name=$1 dir=$2 source=$3 omit=$4 uvargs=$5
  shift 5
  echo "== $name"
  export COVERAGE_FILE="$OUT/$name.coverage"
  local ok=1 total="-"
  # $uvargs is split into words on purpose (e.g. "--group dev").
  # shellcheck disable=SC2086
  if ! (cd "$ROOT/$dir" && uv run --python 3.12 $uvargs --with coverage \
        coverage run --source="$source" --omit="$omit" -m "$@" >"$OUT/$name.test.log" 2>&1); then
    ok=0
    echo "   tests failed, see $OUT/$name.test.log"
  fi
  if [ -f "$COVERAGE_FILE" ]; then
    # shellcheck disable=SC2086
    (cd "$ROOT/$dir" && uv run --python 3.12 $uvargs --with coverage coverage report --show-missing >"$OUT/$name.txt" 2>&1)
    total=$(tail -n 1 "$OUT/$name.txt" | awk '{print $NF}')
    # shellcheck disable=SC2086
    (cd "$ROOT/$dir" && uv run --python 3.12 $uvargs --with coverage coverage json -o "$OUT/$name.json" >/dev/null 2>&1 &&
      python3 "$ROOT/scripts/untested_functions.py" "$OUT/$name.json" --root . >"$OUT/$name.untested.md")
    # shellcheck disable=SC2086
    (cd "$ROOT/$dir" && uv run --python 3.12 $uvargs --with coverage coverage report --fail-under=$THRESHOLD >/dev/null 2>&1) || ok=0
  else
    ok=0
  fi
  [ "$ok" = 1 ] && SUMMARY+=("| $name | $total | ok |") || { SUMMARY+=("| $name | $total | **FAIL** |"); FAILED=1; }
}

py ml-api          src/api       app            "tests/*,*/tests/*" "--group dev"  unittest discover -s tests -t .
py trend-api       src/trend_api app            "tests/*,*/tests/*" "--group dev"  pytest -q
py trend-model     src/trends    trends         "tests/*,*/tests/*" "--group dev"  pytest -q
py collector       src/collect   collect        "tests/*,*/tests/*" ""             unittest discover -b -s . -t . -p "test_*.py"
py crawler         src/crawl     .              "tests/*,.venv/*"   ""             unittest discover -s tests -t .
py ingest-retrieve .             src/ingest,src/retrieve "tests/*,*/tests/*" "--no-project" unittest discover -s tests

echo "== frontend"
ok=1
(cd "$ROOT/src/frontend" && npm run test:coverage >"$OUT/frontend.test.log" 2>&1) || { ok=0; echo "   see $OUT/frontend.test.log"; }
total="-"
if [ -f "$ROOT/src/frontend/coverage/coverage-summary.json" ]; then
  total=$(cd "$ROOT/src/frontend" && node -e 'console.log(require("./coverage/coverage-summary.json").total.lines.pct + "%")')
  (cd "$ROOT/src/frontend" && node ../../scripts/untested_functions.mjs coverage/coverage-final.json >"$OUT/frontend.untested.md")
fi
[ "$ok" = 1 ] && SUMMARY+=("| frontend | $total | ok |") || { SUMMARY+=("| frontend | $total | **FAIL** |"); FAILED=1; }

echo
echo "| Component | Line coverage | >= $THRESHOLD % and tests pass |"
echo "|---|---|---|"
printf '%s\n' "${SUMMARY[@]}"
echo
echo "Details (missing lines, untested functions, test logs): $OUT"
exit "$FAILED"
