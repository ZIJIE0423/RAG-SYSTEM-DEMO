"""Generate the deterministic, SQL-only M1 acceptance dataset."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from app.scripts.generate_synthetic_m1_data import build_snapshot


DATASET_VERSION = "m1-structured-sql-v2"
TENANT_ID = "weouc-synthetic"
FIELD_QUERIES = {
    "course_name": "查询课程代码 {code} 的课程名称",
    "credits": "课程代码 {code} 多少学分？",
    "course_category": "课程代码 {code} 属于什么课程类别？",
    "department": "课程代码 {code} 的开课学院是什么？",
    "campus": "课程代码 {code} 在哪个校区？",
    "teacher_name": "课程代码 {code} 的授课教师是谁？",
    "capacity": "课程代码 {code} 的课程容量是多少？",
    "remaining_capacity": "课程代码 {code} 还有多少余量？",
    "semester": "课程代码 {code} 是哪个学期开课？",
}
NAME_FIELD_QUERIES = {
    "credits": "《{name}》多少学分？",
    "department": "《{name}》由哪个学院开设？",
    "campus": "《{name}》在哪个校区？",
    "teacher_name": "《{name}》的老师是谁？",
    "remaining_capacity": "《{name}》还有多少余量？",
}


def _found_case(index: int, course: dict, *, by_name: bool) -> dict:
    templates = NAME_FIELD_QUERIES if by_name else FIELD_QUERIES
    field = tuple(templates)[index % len(templates)]
    query = templates[field].format(code=course["course_code"], name=course["course_name"])
    return {
        "case_id": f"M1-SQL-{index + 1:03d}",
        "dataset_version": DATASET_VERSION,
        "scenario": "structured_course_fact",
        "data_classification": "synthetic_evaluation",
        "query": query,
        "tenant_id": TENANT_ID,
        "lookup": (
            {"course_name": course["course_name"]}
            if by_name else {"course_code": course["course_code"]}
        ),
        "requested_field": field,
        "expected_value": "2026-2027-1" if field == "semester" else course[field],
        "expected_route": "mysql_query",
        "expected_source_type": "official_structured_snapshot",
        "expected_tools": ["mysql_query"],
        "should_abstain": False,
        "evidence_requirement": "official_structured_snapshot_record",
    }


def _missing_case(index: int) -> dict:
    code = f"MISS{index + 1:03d}"
    return {
        "case_id": f"M1-SQL-{index + 1:03d}",
        "dataset_version": DATASET_VERSION,
        "scenario": "structured_missing_record",
        "data_classification": "synthetic_evaluation",
        "query": f"课程代码 {code} 多少学分？",
        "tenant_id": TENANT_ID,
        "lookup": {"course_code": code},
        "requested_field": "credits",
        "expected_value": None,
        "expected_route": "mysql_query",
        "expected_source_type": "official_structured_snapshot",
        "expected_tools": ["mysql_query"],
        "should_abstain": True,
        "evidence_requirement": "no_matching_structured_record",
    }


def build_test_cases(size: int = 200) -> list[dict]:
    """Build independent structured cases: 80% facts and 20% safe refusals."""
    if size < 50:
        raise ValueError("size must be at least 50 for stable M1 strata")
    fact_count = round(size * 0.8)
    snapshot = build_snapshot(fact_count)
    cases = [
        _found_case(index, course, by_name=index >= fact_count // 2)
        for index, course in enumerate(snapshot["courses"])
    ]
    cases.extend(_missing_case(index) for index in range(fact_count, size))
    return cases


def write_test_cases(output: Path, size: int) -> Counter:
    cases = build_test_cases(size)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for case in cases:
            handle.write(json.dumps(case, ensure_ascii=False) + "\n")
    return Counter(case["scenario"] for case in cases)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate SQL-only M1 evaluation cases")
    parser.add_argument("--size", type=int, default=200)
    parser.add_argument("--output", type=Path, default=Path("app/eval/test_cases.jsonl"))
    args = parser.parse_args()
    distribution = write_test_cases(args.output, args.size)
    print(f"Generated {args.size} {DATASET_VERSION} cases at {args.output}.")
    print(f"Scenario distribution: {dict(sorted(distribution.items()))}")


if __name__ == "__main__":
    main()
