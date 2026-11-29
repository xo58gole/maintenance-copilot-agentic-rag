# One command from a fresh clone to a running maintenance copilot (Windows PowerShell).
#
#   .\run.ps1                 set up, build everything, test, evaluate, then serve
#   .\run.ps1 -NoServe        stop after the evaluation
#   .\run.ps1 -SkipManuals    don't re-download the FAA PDFs (~84 MB)
#   .\run.ps1 -SkipEval       don't run the evaluation (it takes 20-50 minutes on a CPU)
#   .\run.ps1 -Fast           -SkipManuals -SkipEval, for a quick look
#
# If PowerShell blocks the script, run it like this instead:
#   powershell -ExecutionPolicy Bypass -File .\run.ps1

param(
    [switch]$NoServe,
    [switch]$SkipManuals,
    [switch]$SkipEval,
    [switch]$Fast
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ($Fast) { $SkipManuals = $true; $SkipEval = $true }

$py = ".\.venv\Scripts\python.exe"

function Step($title, [scriptblock]$cmd) {
    Write-Host "`n== $title" -ForegroundColor Cyan
    & $cmd
    if ($LASTEXITCODE -ne 0) { throw "Step failed: $title" }
}

function Note($text) { Write-Host "   $text" -ForegroundColor DarkGray }

if (-not (Test-Path $py)) {
    Step "Create virtual environment (.venv)" { python -m venv .venv }
}
Step "Install packages" {
    & $py -m pip install --quiet --upgrade pip
    & $py -m pip install --quiet -r requirements-dev.txt
    & $py -m pip install --quiet -e .
}

Step "Download NASA C-MAPSS FD001" { & $py scripts\download_data.py }
Step "Generate the synthetic maintenance log" { & $py scripts\build_log.py }
Step "Build the DuckDB fleet database" { & $py scripts\build_db.py }

if ($SkipManuals) {
    Note "Skipping the FAA download. The committed chunk index is used as it is."
} else {
    Step "Download the FAA powerplant handbook chapters (~84 MB)" { & $py scripts\fetch_manuals.py }
    Step "Extract and chunk the manual corpus" { & $py scripts\build_corpus.py }
}

# Embeddings are committed, so this is only needed after the corpus changes.
$needEmbeddings = -not (Test-Path "data\corpus\embeddings.parquet")
if ($needEmbeddings) {
    Step "Build embeddings (needs Ollama)" { & $py scripts\build_embeddings.py }
} else {
    Note "Using the committed embeddings. Delete data\corpus\embeddings.parquet to rebuild."
}

Step "Run tests" { & $py -m pytest -q }

# The RUL tool prefers project 03's live API and falls back to recorded responses.
$rulUp = $false
try {
    Invoke-RestMethod "http://127.0.0.1:8000/health" -TimeoutSec 2 | Out-Null
    $rulUp = $true
} catch { $rulUp = $false }
if ($rulUp) {
    Note "Remaining-life API is up on port 8000; the RUL tool will call it live."
} else {
    Note "Remaining-life API is not running; the RUL tool will use the recorded responses"
    Note "in data\fixtures\rul. To run it live, start turbofan-rul-predictor with its own run.ps1."
}

if ($SkipEval) {
    Note "Skipping the evaluation. Published numbers live in eval\results.json."
} else {
    Step "Evaluate the held-out split (20-50 minutes on a CPU)" { & $py -m eval.run --split held_out }
}

Write-Host "`nDone." -ForegroundColor Green

if (-not $NoServe) {
    Write-Host "Starting the copilot. Open http://127.0.0.1:8010  (Ctrl+C to stop)" -ForegroundColor Green
    & $py -m uvicorn maintenance_copilot.api:app --port 8010
}
