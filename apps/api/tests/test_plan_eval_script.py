"""실제 계획서 그래프로 Eval 산출물의 버전 보존과 미평가 처리를 검증한다."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "eval" / "plan_eval.py"
spec = importlib.util.spec_from_file_location("plan_eval_script", SCRIPT)
assert spec and spec.loader
evaluation = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = evaluation
spec.loader.exec_module(evaluation)


@pytest.fixture
def case():
    return json.loads(evaluation.CASES.read_text(encoding="utf-8"))["cases"][0]


async def test_demo_preserves_drafts_grades_and_unique_artifacts(case, tmp_path, monkeypatch):
    monkeypatch.setattr(evaluation, "RESULTS", tmp_path)
    results, records, models = await evaluation.run([case], demo=True)
    metrics = results[0][1]
    assert len(metrics["stages"]) == 2
    assert metrics["stages"][0]["metrics"]["rubric"] == 56
    assert metrics["stages"][1]["metrics"]["rubric"] == 80
    versions = metrics["versions"]
    assert len(versions) == 2 * len(evaluation._sections(case))
    assert all(r.get("evaluation") and r.get("code_checks") for r in versions)
    assert versions[0]["text"] != versions[1]["text"]

    first = evaluation.save_results("baseline", results, records, models, True)
    second = evaluation.save_results("baseline", results, records, models, True)
    assert first != second and first.exists() and second.exists()
    artifact = json.loads(first.with_suffix(".json").read_text(encoding="utf-8"))
    assert artifact["demo"] is True
    assert artifact["cost_usd"] == "0"
    assert artifact["cases"][0]["input"] == case
    assert artifact["cases"][0]["versions"] == versions
    assert artifact["cases"][0]["elapsed_seconds"] >= 0
    report = first.read_text(encoding="utf-8")
    assert "| 초안 |" in report and "| 개선 1회 |" in report
    assert "+24.0" in report and "직전 버전 대비" in report
    assert "가짜 LLM" in report


def test_partial_evaluation_is_not_a_pass(case):
    store = evaluation.MemoryStore(evaluation._job(case, {}))
    for section in evaluation._sections(case):
        store.add_version(
            1,
            {
                "section_key": section.key,
                "version": 1,
                "iteration": 0,
                "text": "본문",
            },
        )
    first = next(iter(store.versions.values()))
    first["scores"] = {"rubric_total": 100}
    metrics = evaluation.measure(case, store)
    assert metrics["rubric"] == 100
    assert "평가 점수가 없는 섹션이 있음" in evaluation.judge(case["expect"], metrics)


def test_snapshots_carry_unchanged_sections_and_keep_regressions(case):
    store = evaluation.MemoryStore(evaluation._job(case, {}))
    keys = [s.key for s in evaluation._sections(case)]
    for key in keys:
        store.add_version(
            1,
            {
                "section_key": key,
                "version": 1,
                "iteration": 0,
                "text": "초안",
                "scores": {"rubric_total": 80},
            },
        )
    store.add_version(
        1,
        {
            "section_key": keys[0],
            "version": 2,
            "iteration": 1,
            "text": "더 낮은 개선본",
            "scores": {"rubric_total": 40},
        },
    )
    captured = evaluation.capture(case, store)
    assert captured["stages"][1]["section_versions"][keys[1]] == 1
    assert captured["stages"][1]["section_versions"][keys[0]] == 2
    assert captured["stages"][0]["metrics"]["rubric"] == 80
    assert captured["stages"][1]["metrics"]["rubric"] == 72
    assert len(captured["versions"]) == len(keys) + 1


def test_empty_snapshot_and_unsafe_label(case, tmp_path, monkeypatch):
    monkeypatch.setattr(evaluation, "RESULTS", tmp_path)
    store = evaluation.MemoryStore(evaluation._job(case, {}))
    snapshot = evaluation.capture(case, store)["stages"][0]
    assert snapshot["metrics"]["sections"] == "0/5"
    assert snapshot["metrics"]["rubric"] is None
    with pytest.raises(ValueError, match="label"):
        evaluation.save_results("../outside", [], [], {}, True)
    assert list(tmp_path.iterdir()) == []
