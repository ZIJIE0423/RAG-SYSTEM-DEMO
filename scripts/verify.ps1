param(
    [switch]$SkipSync
)

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$env:UV_CACHE_DIR = Join-Path $projectRoot ".uv-cache"

Push-Location $projectRoot
try {
    if (-not $SkipSync) {
        uv sync --locked
        if ($LASTEXITCODE -ne 0) {
            throw "Dependency synchronization failed with exit code $LASTEXITCODE"
        }
    }

    uv run pytest -q
    if ($LASTEXITCODE -ne 0) {
        throw "Test suite failed with exit code $LASTEXITCODE"
    }

    uv run python app/eval/run_eval.py
    if ($LASTEXITCODE -ne 0) {
        throw "M1 evaluation failed with exit code $LASTEXITCODE"
    }

    uv run python app/eval/run_safety_eval.py
    if ($LASTEXITCODE -ne 0) {
        throw "Safety evaluation failed with exit code $LASTEXITCODE"
    }

    uv run python app/eval/run_rag_eval.py
    if ($LASTEXITCODE -ne 0) {
        throw "Offline RAG evaluation failed with exit code $LASTEXITCODE"
    }
}
finally {
    Pop-Location
}
