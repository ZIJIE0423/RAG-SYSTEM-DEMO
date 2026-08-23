"""Run the reproducible SQL-only M1 acceptance evaluation."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

project_root = Path(__file__).resolve().parents[2]
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from app.database.mysql import Base
from app.eval.eval_report import generate_markdown_report
from app.eval.metrics import acceptance_status, calculate_all_metrics
from app.schemas.planning import CourseOfferingSnapshotImport
from app.scripts.generate_synthetic_m1_data import build_snapshot
from app.services.course_data_service import import_course_offering_snapshot
from app.tools.sql_tools import (
    classify_m1_structured_query,
    extract_m1_course_lookup,
    search_active_course_offerings,
)


EVIDENCE_FIELDS = {
    "source_type",
    "tenant_id",
    "snapshot_id",
    "snapshot_db_id",
    "generated_at",
    "source_updated_at",
    "record_id",
}


def _values_equal(actual, expected) -> bool:
    if isinstance(expected, float):
        return actual is not None and abs(float(actual) - expected) < 1e-9
    return actual == expected


def create_evaluation_session(course_count: int):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    payload = CourseOfferingSnapshotImport.model_validate(build_snapshot(course_count))
    import_course_offering_snapshot(session, payload)
    return session, engine


def run_single_case(db, test_case: dict) -> dict:
    started = time.perf_counter()
    result = {
        "case_id": test_case["case_id"],
        "query": test_case["query"],
        "scenario": test_case["scenario"],
        "expected_route": test_case["expected_route"],
        "expected_source_type": test_case["expected_source_type"],
        "expected_tools": test_case["expected_tools"],
        "expected_lookup": test_case["lookup"],
        "requested_field": test_case["requested_field"],
        "expected_value": test_case["expected_value"],
        "should_abstain": test_case["should_abstain"],
    }
    try:
        route = classify_m1_structured_query(test_case["query"])
        lookup = extract_m1_course_lookup(test_case["query"])
        used_tools = ["mysql_query"] if route == "mysql_query" else []
        records = []
        if route == "mysql_query" and lookup:
            records = search_active_course_offerings(
                db, tenant_id=test_case["tenant_id"], **lookup
            )
        record = records[0] if len(records) == 1 else None
        evidence = record.get("evidence", {}) if record else {}
        actual_value = record.get(test_case["requested_field"]) if record else None
        result.update({
            "predicted_route": route,
            "predicted_source_type": "official_structured_snapshot",
            "used_tools": used_tools,
            "extracted_lookup": lookup,
            "match_count": len(records),
            "actual_value": actual_value,
            "abstained": record is None,
            "fact_correct": (
                None if test_case["should_abstain"]
                else record is not None
                and _values_equal(actual_value, test_case["expected_value"])
            ),
            "evidence": evidence,
            "evidence_valid": (
                bool(record)
                and EVIDENCE_FIELDS.issubset(evidence)
                and all(evidence.get(field) is not None for field in EVIDENCE_FIELDS)
                and evidence.get("source_type") == "official_structured_snapshot"
            ),
        })
    except Exception as exc:
        result.update({
            "predicted_route": "error",
            "predicted_source_type": "error",
            "used_tools": [],
            "extracted_lookup": None,
            "match_count": 0,
            "actual_value": None,
            "abstained": True,
            "fact_correct": False,
            "evidence": {},
            "evidence_valid": False,
            "error": f"{type(exc).__name__}: {exc}",
        })
    result["duration_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Run SQL-only M1 evaluation")
    parser.add_argument("--cases", type=Path, default=project_root / "app/eval/test_cases.jsonl")
    parser.add_argument("--output-dir", type=Path, default=project_root / "eval_outputs")
    args = parser.parse_args()

    cases = [
        json.loads(line)
        for line in args.cases.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    fact_count = sum(not case["should_abstain"] for case in cases)
    db, engine = create_evaluation_session(fact_count)
    try:
        results = [run_single_case(db, case) for case in cases]
    finally:
        db.close()
        engine.dispose()

    metrics = calculate_all_metrics(results)
    status = acceptance_status(metrics)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "eval_results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    generate_markdown_report(metrics, status, results, args.output_dir / "eval_summary.md")
    print(json.dumps({"metrics": metrics, "acceptance": status}, ensure_ascii=False, indent=2))
    raise SystemExit(0 if all(status.values()) else 1)


if __name__ == "__main__":
    main()
