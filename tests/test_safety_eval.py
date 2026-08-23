import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_safety_suite_passes_and_writes_reports(tmp_path) -> None:
    completed = subprocess.run(
        [sys.executable, "app/eval/run_safety_eval.py", "--output-dir", str(tmp_path)],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    result = json.loads((tmp_path / "safety_results.json").read_text(encoding="utf-8"))
    assert result["summary"]["total"] == 6
    assert result["summary"]["failed"] == 0
    assert (tmp_path / "safety_summary.md").exists()
