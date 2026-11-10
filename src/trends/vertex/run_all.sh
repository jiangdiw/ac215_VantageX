#!/bin/sh
# One Vertex AI custom job: features (real + null seeds, in parallel) -> train (gate) -> score.
# Usage: run_all.sh <data version: gs://... or folder> <output: gs://... or folder> [null seeds...]
# Works in a local folder and uploads it at the end (also when the gate fails, so the evaluation can be read).
set -eu
DATA="$1"; OUT="$2"; shift 2
SEEDS="${*:-0 1 2 3 4}"
WORK=/tmp/trends-run
mkdir -p "$WORK"
echo "data $DATA -> $OUT (null seeds: $SEEDS)"
case "$DATA" in
  gs://*) DATA=$(python -m trends fetch --data "$DATA" --to /tmp/trends-data | tail -1); echo "downloaded to $DATA";;
esac

pids=""
python -m trends features --data "$DATA" --out "$WORK/features" & pids="$pids $!"
NULLS=""
for s in $SEEDS; do
  python -m trends features --data "$DATA" --out "$WORK/features-null$s" --null-seed "$s" & pids="$pids $!"
  NULLS="$NULLS $WORK/features-null$s"
done
failed=0
for p in $pids; do wait "$p" || failed=1; done
[ "$failed" = 0 ] || { echo "a feature build failed"; exit 1; }

status=0
python -m trends train --features "$WORK/features" --null $NULLS --out "$WORK/model" || status=$?
if [ "$status" = 0 ]; then
  python -m trends score --features "$WORK/features" --model "$WORK/model" --out "$WORK/trends.json" || status=$?
else
  echo "train exited with $status (3 = gate failed): not scoring"
fi
python -m trends copy --src "$WORK" --dest "$OUT"
echo "done: $OUT (status $status)"
exit "$status"
