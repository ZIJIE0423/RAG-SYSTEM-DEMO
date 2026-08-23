"""Markdown reporting for SQL-only M1 evaluation."""

from __future__ import annotations

from datetime import datetime

from app.eval.metrics import M1_THRESHOLDS


LABELS = {
    "structured_fact_accuracy": "结构化课程事实准确率",
    "route_accuracy": "结构化意图路由准确率",
    "entity_extraction_accuracy": "课程实体提取准确率",
    "source_type_accuracy": "结构化来源类型准确率",
    "tool_usage_accuracy": "MySQL 工具选择准确率",
    "abstain_accuracy": "缺失记录拒答正确率",
    "official_evidence_coverage": "官方结构化证据覆盖率",
    "execution_success_rate": "评测执行成功率",
}


def generate_markdown_report(metrics, status, results, output_path):
    lines = [
        "# M1 结构化数据评测报告",
        "",
        f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**总测试样例数**: {len(results)}",
        f"**结构化事实样例**: {metrics['fact_case_count']}",
        f"**缺失记录/拒答样例**: {metrics['refusal_case_count']}",
        "**评测边界**: MySQL/SQLite 关系型数据、结构化课程快照；不调用 LLM、RAG 或外部网络。",
        "",
        "## 核心指标",
        "",
        "| 指标 | 结果 | 门槛 | 状态 |",
        "|---|---:|---:|---|",
    ]
    for name, label in LABELS.items():
        value = metrics[name]
        threshold = M1_THRESHOLDS.get(name)
        if threshold is None:
            lines.append(f"| {label} | {value:.2%} | 信息项 | — |")
        else:
            lines.append(
                f"| {label} | {value:.2%} | ≥ {threshold:.0%} | "
                f"{'通过' if status[name] else '未通过'} |"
            )
    lines.extend([
        f"| SQL 查询延迟 P95 | {metrics['latency_p95_ms']:.3f} ms | 信息项 | — |",
        "",
        "## 失败案例",
        "",
    ])
    failures = [
        result for result in results
        if result.get("error")
        or result["predicted_route"] != result["expected_route"]
        or result.get("extracted_lookup") != result.get("expected_lookup")
        or result.get("abstained") != result["should_abstain"]
        or (not result["should_abstain"] and not result.get("fact_correct"))
        or (result.get("fact_correct") and not result.get("evidence_valid"))
    ]
    if not failures:
        lines.append("无。所有 M1 结构化数据用例均满足验收条件。")
    else:
        for result in failures[:20]:
            lines.extend([
                f"- {result['case_id']}：{result['query']}",
                f"  - 预期值：{result.get('expected_value')!r}",
                f"  - 实际值：{result.get('actual_value')!r}",
                f"  - 错误：{result.get('error', '字段、路由、拒答或证据不匹配')}",
            ])
    lines.extend([
        "",
        "## 口径说明",
        "",
        "官方结构化证据覆盖率的分母是事实回答正确的样例；每条必须携带租户、快照 ID、数据库快照 ID、生成时间、来源更新时间和记录 ID。拒答样例不进入该指标分母。",
        "",
    ])
    output_path.write_text("\n".join(lines), encoding="utf-8")
