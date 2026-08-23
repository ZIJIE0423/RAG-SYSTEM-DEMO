from app.eval.run_rag_eval import evaluate


def test_offline_rag_suite_passes() -> None:
    summary, results = evaluate()
    assert summary["total"] == 5
    assert summary["failed"] == 0
    assert all(result["passed"] for result in results)
