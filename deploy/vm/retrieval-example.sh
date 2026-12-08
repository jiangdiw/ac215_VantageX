#!/bin/bash
# Produce the documented retrieval example (MS2 deliverable) from the live ML API on VM vantagex-ml:
# one peer-index query and one grounded draft request, with the exact inputs and outputs.
# Usage (repo root): deploy/vm/retrieval-example.sh "<query>" [source_text] > docs/ms2/retrieval_example.md
# With a second argument, that text is sent as one of the author's sources (the web app does this with the user's own).
set -euo pipefail
QUERY=${1:-"LLM-as-judge reliability"}
SOURCE=${2:-}
VM=${VM:-vantagex-ml}; ZONE=${ZONE:-us-central1-a}
REQ1=$(python3 -c 'import json,sys; print(json.dumps({"query": sys.argv[1], "k": 5}))' "$QUERY")
REQ2=$(python3 -c 'import json,sys
d = {"idea": sys.argv[1] + ": what we found and what we changed.", "n": 2, "context_k": 3}
if sys.argv[2]: d["sources"] = [{"material_id": "example", "title": "Example source", "text": sys.argv[2]}]
print(json.dumps(d))' "$QUERY" "$SOURCE")
TMP=$(mktemp)
gcloud compute ssh "$VM" --zone "$ZONE" --quiet --command "
  echo '{\"health\":'; curl -s localhost:8080/health
  echo ',\"retrieve_request\":$REQ1,\"retrieve\":'; curl -s -X POST localhost:8080/retrieve -H 'content-type: application/json' -d '$REQ1'
  echo ',\"draft_request\":$REQ2,\"draft\":'; curl -s -X POST localhost:8080/draft -H 'content-type: application/json' -d '$REQ2'
  echo '}'" > "$TMP" 2>/dev/null
python3 "$(dirname "$0")/format_example.py" "$TMP"
rm -f "$TMP"
