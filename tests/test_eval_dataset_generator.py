from __future__ import annotations

import json

import pytest

from generate_test_cases import DATASET_VERSION, build_test_cases, write_test_cases


def test_m1_dataset_is_synthetic_and_stratified() -> None:
    cases = build_test_cases(200)

    assert len(cases) == 200
    assert len({case["case_id"] for case in cases}) == 200
    assert len({case["query"] for case in cases}) == 200
    assert {case["expected_route"] for case in cases} == {"mysql_query"}
    assert {case["scenario"] for case in cases} == {
        "structured_course_fact",
        "structured_missing_record",
    }
    assert sum(not case["should_abstain"] for case in cases) == 160
    assert sum(case["should_abstain"] for case in cases) == 40
    assert all(case["dataset_version"] == DATASET_VERSION for case in cases)
    assert all(case["data_classification"] == "synthetic_evaluation" for case in cases)
    assert all("rag" not in json.dumps(case).lower() for case in cases)


def test_writer_emits_jsonl(tmp_path) -> None:
    output = tmp_path / "test_cases.jsonl"
    distribution = write_test_cases(output, 200)

    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 200
    assert sum(distribution.values()) == 200


def test_generator_rejects_dataset_smaller_than_seed_coverage() -> None:
    with pytest.raises(ValueError, match="at least 50"):
        build_test_cases(49)
