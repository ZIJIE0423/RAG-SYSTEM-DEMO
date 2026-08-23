"""Metrics for the bounded SQL-only M1 acceptance suite."""

from __future__ import annotations

import math


def _ratio(results: list[dict], predicate) -> float:
    return sum(1 for result in results if predicate(result)) / len(results) if results else 0.0


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * 0.95) - 1)]


def calculate_all_metrics(results: list[dict]) -> dict:
    fact_results = [result for result in results if not result["should_abstain"]]
    evidence_results = [result for result in fact_results if result.get("fact_correct")]
    return {
        "structured_fact_accuracy": _ratio(fact_results, lambda r: r.get("fact_correct") is True),
        "route_accuracy": _ratio(
            results, lambda r: r["predicted_route"] == r["expected_route"]
        ),
        "entity_extraction_accuracy": _ratio(
            results, lambda r: r.get("extracted_lookup") == r.get("expected_lookup")
        ),
        "source_type_accuracy": _ratio(
            results,
            lambda r: r["predicted_source_type"] == r["expected_source_type"],
        ),
        "tool_usage_accuracy": _ratio(
            results, lambda r: r.get("used_tools", []) == r.get("expected_tools", [])
        ),
        "abstain_accuracy": _ratio(
            results, lambda r: r.get("abstained") == r["should_abstain"]
        ),
        "official_evidence_coverage": _ratio(
            evidence_results, lambda r: r.get("evidence_valid") is True
        ),
        "execution_success_rate": _ratio(results, lambda r: not r.get("error")),
        "latency_p95_ms": _p95([float(r.get("duration_ms", 0.0)) for r in results]),
        "fact_case_count": len(fact_results),
        "refusal_case_count": len(results) - len(fact_results),
    }


M1_THRESHOLDS = {
    "structured_fact_accuracy": 0.95,
    "route_accuracy": 0.90,
    "entity_extraction_accuracy": 0.90,
    "tool_usage_accuracy": 0.90,
    "abstain_accuracy": 0.95,
    "official_evidence_coverage": 1.00,
    "execution_success_rate": 1.00,
}


def acceptance_status(metrics: dict) -> dict[str, bool]:
    return {
        name: metrics[name] >= threshold
        for name, threshold in M1_THRESHOLDS.items()
    }
