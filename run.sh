#!/usr/bin/env bash
# One command from a fresh clone to a running maintenance copilot (macOS / Linux).
#
#   ./run.sh                  set up, build everything, test, evaluate, then serve
#   ./run.sh --no-serve       stop after the evaluation
#   ./run.sh --skip-manuals   don't re-download the FAA PDFs (~84 MB)
#   ./run.sh --skip-eval      don't run the evaluation (20-50 minutes on a CPU)
#   ./run.sh --fast           --skip-manuals --skip-eval

set -euo pipefail
cd "$(dirname "$0")"

no_serve=0
skip_manuals=0
skip_eval=0
for arg in "$@"; do
  case "$arg" in
    --no-serve) no_serve=1 ;;
    --skip-manuals) skip_manuals=1 ;;
    --skip-eval) skip_eval=1 ;;
    --fast) skip_manuals=1; skip_eval=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

py=".venv/bin/python"

step() { printf '\n== %s\n' "$1"; }
note() { printf '   %s\n' "$1"; }

if [ ! -x "$py" ]; then
  step "Create virtual environment (.venv)"
  python3 -m venv .venv
fi

step "Install packages"
"$py" -m pip install --quiet --upgrade pip
"$py" -m pip install --quiet -r requirements-dev.txt
"$py" -m pip install --quiet -e .

step "Download NASA C-MAPSS FD001"
"$py" scripts/download_data.py

step "Generate the synthetic maintenance log"
"$py" scripts/build_log.py

step "Build the DuckDB fleet database"
"$py" scripts/build_db.py

if [ "$skip_manuals" -eq 1 ]; then
  note "Skipping the FAA download. The committed chunk index is used as it is."
else
  step "Download the FAA powerplant handbook chapters (~84 MB)"
  "$py" scripts/fetch_manuals.py
  step "Extract and chunk the manual corpus"
  "$py" scripts/build_corpus.py
fi

if [ ! -f data/corpus/embeddings.parquet ]; then
  step "Build embeddings (needs Ollama)"
  "$py" scripts/build_embeddings.py
else
  note "Using the committed embeddings. Delete data/corpus/embeddings.parquet to rebuild."
fi

step "Run tests"
"$py" -m pytest -q

if curl -fsS --max-time 2 http://127.0.0.1:8000/health >/dev/null 2>&1; then
  note "Remaining-life API is up on port 8000; the RUL tool will call it live."
else
  note "Remaining-life API is not running; the RUL tool will use the recorded responses"
  note "in data/fixtures/rul. To run it live, start turbofan-rul-predictor with its own run.sh."
fi

if [ "$skip_eval" -eq 1 ]; then
  note "Skipping the evaluation. Published numbers live in eval/results.json."
else
  step "Evaluate the held-out split (20-50 minutes on a CPU)"
  "$py" -m eval.run --split held_out
fi

printf '\nDone.\n'

if [ "$no_serve" -eq 0 ]; then
  printf 'Starting the copilot. Open http://127.0.0.1:8010  (Ctrl+C to stop)\n'
  "$py" -m uvicorn maintenance_copilot.api:app --port 8010
fi
