#!/bin/sh
# One Vertex AI custom job: features (real + null seeds, in parallel) -> train (gate) -> score.
# Usage: run_all.sh <data version folder> <output folder> [null seeds...]
# Paths under /gcs/<bucket>/ are Cloud Storage, mounted by Vertex AI.
set -eu
DATA="$1"; OUT="$2"; shift 2
SEEDS="${*:-0 1 2 3 4}"
echo "data $DATA -> $OUT (null seeds: $SEEDS)"

pids=""
python -m trends features --data "$DATA" --out "$OUT/features" & pids="$pids $!"
NULLS=""
for s in $SEEDS; do
  python -m trends features --data "$DATA" --out "$OUT/features-null$s" --null-seed "$s" & pids="$pids $!"
  NULLS="$NULLS $OUT/features-null$s"
done
failed=0
for p in $pids; do wait "$p" || failed=1; done
[ "$failed" = 0 ] || { echo "a feature build failed"; exit 1; }

# exit status 3 = the model did not pass its gate: stop before scoring
python -m trends train --features "$OUT/features" --null $NULLS --out "$OUT/model"
python -m trends score --features "$OUT/features" --model "$OUT/model" --out "$OUT/trends.json"
echo "done: $OUT"
