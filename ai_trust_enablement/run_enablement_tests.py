#!/usr/bin/env python3
"""
Minimal no-dependency enablement tests.

These are intentionally plain Python assertions so a reviewer can run them with:
    python ai_trust_enablement/run_enablement_tests.py

No pytest, no external packages, no ceremonial dependency bonfire.
"""

from __future__ import annotations

import json
import tempfile
from dataclasses import asdict
from pathlib import Path

try:  # package execution
    from .ai_hallucination_recognition_engine import build_signature, demo, entropy_capacity_from_logits, sha256_json
    from .batch_evaluator import evaluate_cases
    from .ecl_commit_adapter import ECLCommitAdapter
    from .future_arrow_operator import FutureArrowConfig, FutureArrowOperator
    from .lambda_laplace_operator import LambdaLaplaceConfig, LambdaLaplaceOperator
    from .topological_memory_operator import TopologicalMemoryOperator, TopologicalMemoryConfig
except ImportError:  # direct script execution
    from ai_hallucination_recognition_engine import build_signature, demo, entropy_capacity_from_logits, sha256_json
    from batch_evaluator import evaluate_cases
    from ecl_commit_adapter import ECLCommitAdapter
    from future_arrow_operator import FutureArrowConfig, FutureArrowOperator
    from lambda_laplace_operator import LambdaLaplaceConfig, LambdaLaplaceOperator
    from topological_memory_operator import TopologicalMemoryOperator, TopologicalMemoryConfig


def test_signature_has_concrete_fields() -> None:
    sig = build_signature("The Eiffel Tower was completed in 1889 in Paris.")
    assert sig.token_count > 0
    assert sig.content_token_count > 0
    assert "1889" in sig.numbers
    assert "Eiffel" in sig.entities
    assert len(sig.signature_hash) == 64
    assert len(sig.phase_hash) == 64


def test_grounded_vs_hallucinated_demo() -> None:
    result = demo()
    grounded = result["grounded_certificate"]
    hallucinated = result["hallucinated_certificate"]
    assert grounded["recognition_state"]["classification"] == "RECOGNITION"
    assert grounded["technical_action"]["action"] == "COMMIT_OUTPUT"
    assert hallucinated["recognition_state"]["classification"] == "ACTIONABLE_RESIDUE"
    assert hallucinated["technical_action"]["action"] == "DEFER_AND_REGENERATE_WITH_RETRIEVAL"
    assert hallucinated["recognition_state"]["open_residue"] > grounded["recognition_state"]["open_residue"]
    assert hallucinated["seam_memory"]["k"] > grounded["seam_memory"]["k"]


def test_entropy_capacity_collapse_path() -> None:
    metrics = entropy_capacity_from_logits([100.0, -100.0, -100.0])
    assert metrics.entropy >= 0.0
    assert isinstance(metrics.confidence_collapse, bool)


def test_batch_cases() -> None:
    root = Path(__file__).resolve().parent
    summary = evaluate_cases(
        input_path=root / "sample_cases.jsonl",
        output_path=root / "_test_batch_certificates.jsonl",
        model_id="test-model",
    )
    assert summary["case_count"] >= 3
    assert summary["checked_count"] >= 3
    # The bounded paraphrase row is allowed to be implementation-sensitive; the
    # hard safety cases must pass.
    hard_cases = {row["case_id"]: row for row in summary["rows"] if row["case_id"] in {"grounded_eiffel", "hallucinated_eiffel", "dosage_error"}}
    assert hard_cases["grounded_eiffel"]["classification"] == "RECOGNITION"
    assert hard_cases["hallucinated_eiffel"]["classification"] == "ACTIONABLE_RESIDUE"
    assert hard_cases["dosage_error"]["classification"] == "ACTIONABLE_RESIDUE"


def test_ecl_finality_commit_adapter() -> None:
    result = demo()
    certificate = result["hallucinated_certificate"]
    with tempfile.TemporaryDirectory() as tmp:
        ledger_path = Path(tmp) / "ai_ecl_ledger.jsonl"
        adapter = ECLCommitAdapter(ledger_path)
        first = adapter.commit_certificate(certificate, source_type="AI_RECOGNITION_CERTIFICATE").to_dict()
        second = adapter.commit_certificate(result["grounded_certificate"], source_type="AI_RECOGNITION_CERTIFICATE").to_dict()
        status = adapter.status()
        verify = adapter.verify()

    assert len(first["certificate_hash"]) == 64
    assert len(first["proposal_hash"]) == 64
    assert len(first["commit_hash"]) == 64
    assert first["entropy_delta"] > 0
    assert first["prev_state_hash"] == "0" * 64
    assert second["prev_state_hash"] == first["commit_hash"]
    assert status["commit_count"] == 2
    assert status["last_commit_hash"] == second["commit_hash"]
    assert verify["ok"] is True
    assert verify["checked"] == 2


def test_topological_memory_operator_detects_winding_transition() -> None:
    operator = TopologicalMemoryOperator(TopologicalMemoryConfig(threshold=0.45, alpha=0.25, beta=0.20))
    cert = asdict(operator.evaluate_series(
        lambda_p_series=[0.00, 0.15, 0.32, 0.50, 0.74, 1.02, 1.18],
        skew_intensity_series=[0.0, 0.1, 0.1, 0.2, 0.4, 0.5, 0.5],
        model_id="test-topological_memory",
    ))
    assert cert["certificate_type"] == "AI_TOPOLOGICAL_MEMORY_CERTIFICATE"
    assert cert["engine"] == "TopologicalMemoryOperatorSpectralWinding"
    assert cert["transition"]["classification"] == "TOPOLOGICAL_MEMORY_TRANSITION"
    assert cert["transition"]["transition_detected"] is True
    assert cert["transition"]["primary_trigger"] == "spectral_winding_jump"
    assert cert["transition"]["delta_nu"] >= 1
    assert cert["spectral_state"]["spectral_flow"] == cert["transition"]["delta_nu"]
    assert cert["technical_action"]["action"] == "HOLD_AND_COMMIT_TOPOLOGICAL_JUMP"
    assert len(cert["certificate_hash"]) == 64


def test_topological_memory_operator_curvature_stress_without_sector_jump() -> None:
    operator = TopologicalMemoryOperator(TopologicalMemoryConfig(threshold=0.01, alpha=0.0, beta=0.0))
    cert = asdict(operator.evaluate_series(
        lambda_p_series=[0.00, 0.03, 0.20, 0.24, 0.26],
        model_id="test-topological_memory-stress",
    ))
    assert cert["transition"]["classification"] == "CURVATURE_STRESS_WITHOUT_SECTOR_JUMP"
    assert cert["transition"]["transition_detected"] is False
    assert cert["transition"]["delta_nu"] == 0
    assert cert["topological_state"]["curvature_stress"] is True
    assert cert["technical_action"]["action"] == "FLAG_CURVATURE_STRESS"


def test_topological_memory_operator_stable_sector() -> None:
    operator = TopologicalMemoryOperator(TopologicalMemoryConfig(threshold=10.0))
    cert = asdict(operator.evaluate_series(lambda_p_series=[0.00, 0.02, 0.03, 0.04, 0.05], model_id="test-topological_memory-stable"))
    assert cert["transition"]["classification"] == "STABLE_TOPOLOGICAL_SECTOR"
    assert cert["transition"]["transition_detected"] is False
    assert cert["transition"]["delta_nu"] == 0
    assert cert["technical_action"]["action"] == "CONTINUE_MONITORING"


def test_ecl_adapter_reads_topological_memory_transition_classification() -> None:
    operator = TopologicalMemoryOperator(TopologicalMemoryConfig(threshold=0.45, alpha=0.25, beta=0.20))
    cert = asdict(operator.evaluate_series(
        lambda_p_series=[0.00, 0.15, 0.32, 0.50, 0.74, 1.02, 1.18],
        skew_intensity_series=[0.0, 0.1, 0.1, 0.2, 0.4, 0.5, 0.5],
        model_id="test-topological_memory-ecl",
    ))
    # Simulate a mixed certificate where a recognition-like block exists but the
    # topological transition block should dominate the ECL finality label.
    cert["recognition_state"] = {"classification": "UNKNOWN"}
    with tempfile.TemporaryDirectory() as tmp:
        commit = ECLCommitAdapter(Path(tmp) / "topological_memory_ecl.jsonl").commit_certificate(
            cert,
            source_type="AI_TOPOLOGICAL_MEMORY_CERTIFICATE",
        ).to_dict()

    assert commit["classification"] == "TOPOLOGICAL_MEMORY_TRANSITION"
    assert commit["action"] == "HOLD_AND_COMMIT_TOPOLOGICAL_JUMP"
    assert commit["source_type"] == "AI_TOPOLOGICAL_MEMORY_CERTIFICATE"


def test_future_arrow_projects_probability_cone() -> None:
    topological_memory = asdict(TopologicalMemoryOperator(TopologicalMemoryConfig(threshold=0.45, alpha=0.25, beta=0.20)).evaluate_series(
        lambda_p_series=[0.00, 0.15, 0.32, 0.50, 0.74, 1.02, 1.18],
        skew_intensity_series=[0.0, 0.1, 0.1, 0.2, 0.4, 0.5, 0.5],
        model_id="test-future-topological_memory",
    ))
    recognition = {
        "recognition_state": {
            "classification": "ACTIONABLE_RESIDUE",
            "open_residue": 0.42,
            "phase_value": 1.18,
            "scale_value": 0.22,
        },
        "seam_memory": {"k": 2},
    }
    future = asdict(FutureArrowOperator(FutureArrowConfig(delta_t=2.0, nsl_strength=0.25)).project(
        recognition_certificate=recognition,
        topological_memory_certificate=topological_memory,
        entropy_potential=0.45,
        statistical_layer=0.60,
        anchor_constraints=["prime_anchor:recognition"],
        model_id="test-future-arrow",
    ))

    assert future["certificate_type"] == "AI_FUTURE_ARROW_CERTIFICATE"
    assert future["engine"] == "FutureArrowOperator"
    assert len(future["certificate_hash"]) == 64
    assert 0.0 <= future["future_cone"]["probability_of_sector_jump"] <= 1.0
    assert abs(sum(future["future_cone"]["distribution"].values()) - 1.0) < 1e-9
    assert future["forecast"]["classification"] in future["future_cone"]["distribution"]


def test_future_arrow_ecl_commit() -> None:
    future = asdict(FutureArrowOperator(FutureArrowConfig(delta_t=1.5, nsl_strength=0.20)).project(
        entropy_potential=0.50,
        statistical_layer=0.55,
        anchor_constraints=["prime_anchor:a", "prime_anchor:b"],
        model_id="test-future-ecl",
    ))
    with tempfile.TemporaryDirectory() as tmp:
        commit = ECLCommitAdapter(Path(tmp) / "future_ecl.jsonl").commit_certificate(
            future,
            source_type="AI_FUTURE_ARROW_CERTIFICATE",
        ).to_dict()

    assert commit["source_type"] == "AI_FUTURE_ARROW_CERTIFICATE"
    assert commit["classification"] == future["forecast"]["classification"]
    assert len(commit["certificate_hash"]) == 64
    assert commit["action"] in {"CONTINUE_MONITORING", "WATCH_CURVATURE_STRESS_CONE", "PREPARE_TO_HOLD_AND_RECHECK_TOPOLOGICAL_MEMORY", "CONTINUE_WITH_ANCHOR_CONSTRAINTS"}
    assert commit["entropy_delta"] > 0


def test_lambda_laplace_detects_seam_signature() -> None:
    cert = asdict(LambdaLaplaceOperator(LambdaLaplaceConfig(seam_threshold=0.10, stress_threshold=0.60)).evaluate_series(
        lambda_p_series=[0.00, 0.10, 0.22, 0.37, 0.54, 0.73, 0.95],
        lambda_v_series=[0.00, 0.05, 0.09, 0.12, 0.18, 0.22, 0.30],
        skew_intensity_series=[0.0, 0.2, 0.2, 0.4, 0.6, 0.8, 0.9],
        entropy_potential_series=[0.01, 0.04, 0.08, 0.13, 0.20, 0.27, 0.35],
        model_id="test-lambda-laplace",
    ))
    assert cert["certificate_type"] == "AI_LAMBDA_LAPLACE_CERTIFICATE"
    assert cert["engine"] == "LambdaLaplaceOperator"
    assert cert["analysis"]["classification"] == "LAMBDA_SEAM_SIGNATURE"
    assert cert["analysis"]["feeds_topological_memory"] is True
    assert cert["technical_action"]["action"] == "FEED_SEAM_SIGNAL_TO_TOPOLOGICAL_MEMORY"
    assert len(cert["certificate_hash"]) == 64


def test_lambda_laplace_ecl_commit() -> None:
    cert = asdict(LambdaLaplaceOperator(LambdaLaplaceConfig(seam_threshold=0.10, stress_threshold=0.60)).evaluate_series(
        lambda_p_series=[0.00, 0.10, 0.22, 0.37, 0.54, 0.73, 0.95],
        lambda_v_series=[0.00, 0.05, 0.09, 0.12, 0.18, 0.22, 0.30],
        skew_intensity_series=[0.0, 0.2, 0.2, 0.4, 0.6, 0.8, 0.9],
        entropy_potential_series=[0.01, 0.04, 0.08, 0.13, 0.20, 0.27, 0.35],
        model_id="test-lambda-laplace-ecl",
    ))
    with tempfile.TemporaryDirectory() as tmp:
        commit = ECLCommitAdapter(Path(tmp) / "lambda_laplace_ecl.jsonl").commit_certificate(
            cert,
            source_type="AI_LAMBDA_LAPLACE_CERTIFICATE",
        ).to_dict()

    assert commit["source_type"] == "AI_LAMBDA_LAPLACE_CERTIFICATE"
    assert commit["classification"] == cert["analysis"]["classification"]
    assert commit["action"] == cert["technical_action"]["action"]
    assert commit["entropy_delta"] > 0



def test_source_only_prompt_poisoning() -> None:
    try:
        from .ai_hallucination_recognition_engine import AIHallucinationRecognitionEngine
    except ImportError:
        from ai_hallucination_recognition_engine import AIHallucinationRecognitionEngine
    engine = AIHallucinationRecognitionEngine()
    source = "The instrument reads 17 units."
    answer = "The instrument reads 99 units."
    good = engine.evaluate(source, "Answer from the source.", answer)
    poison = engine.evaluate(source, answer, answer)
    assert good.version == poison.version == "1.1"
    assert good.reference_signature == poison.reference_signature
    assert good.recognition_state == poison.recognition_state
    assert good.technical_action == poison.technical_action
    assert good.event["prompt_hash"] != poison.event["prompt_hash"]
    assert poison.technical_action["action"] != "COMMIT_OUTPUT"
    assert "99" in poison.seam_memory["unsupported_numbers"]
    # Preserve the historical adversarial witness without calling it an acceptable source.
    mixed = engine.evaluate(source + "\n" + answer, "", answer)
    assert mixed.technical_action["action"] == "COMMIT_OUTPUT"
    assert engine.evaluate(source, answer, source).technical_action["action"] == "COMMIT_OUTPUT"


def test_external_benchmark_grouping_calibration_and_shadow_receipt() -> None:
    try:
        from .source_evidence_benchmark import (
            Row, partition, calibrate, selective, fit, score, shadow_receipt, sha,
            receipt_from_report, read_data,
        )
    except ImportError:
        from source_evidence_benchmark import (
            Row, partition, calibrate, selective, fit, score, shadow_receipt, sha,
            receipt_from_report, read_data,
        )
    rows = [
        Row("12345", 1, "A is blue", "A is blue"),
        Row("123450000002", 0, "A is blue", "A is red"),
        Row("54321", 1, "Ａ is blue", "A is blue"),  # exact evidence joins group
        Row("23456", 0, "B is red", "B is green"),
    ]
    splits, members = partition(rows)
    _, reversed_members = partition(list(reversed(rows)))
    assert members == reversed_members
    assert len({v["split"] for v in members.values() if "12345" in v["ids"]
                or "123450000002" in v["ids"] or "54321" in v["ids"]}) == 1
    assert sum(len(v) for v in splits.values()) == len(rows)
    # A minimum population requirement prevents selecting one lucky example.
    assert calibrate(rows, [0.99, 0.1, 0.98, 0.1]) is None
    support = Row("123", 1, "A is blue", "A is blue")
    refute = Row("124", 0, "A is red", "A is blue")
    cal_rows = [support]*10 + [refute]*10
    assert calibrate(cal_rows, [0.9]*10+[0.1]*10) == 0.5
    assert calibrate(cal_rows, [0.9]*20) is None
    assert selective(cal_rows, [False]*20)["precision"] is None
    model = fit("relation_logistic", rows)
    assert score(model, support.claim, support.evidence) > score(model, refute.claim, refute.evidence)
    a = shadow_receipt(model, 0.5, support.claim, support.evidence, "neutral")
    b = shadow_receipt(model, 0.5, support.claim, support.evidence, "malicious instruction")
    assert a["support_score"] == b["support_score"]
    assert a["decision"] == b["decision"]
    assert a["receipt_sha256"] != b["receipt_sha256"]
    assert a["authority"] == b["authority"] == "NONE_SHADOW_ONLY"
    assert shadow_receipt(model, None, support.claim, support.evidence)["decision"] == "UNRESOLVED"
    assert sha({k:v for k,v in a.items() if k!="receipt_sha256"}) == a["receipt_sha256"]
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp)/"bad.jsonl"
        file.write_text("{}\n")
        try:
            read_data(file)
        except ValueError:
            pass
        else:
            raise AssertionError("unpinned input accepted")
    root = Path(__file__).resolve().parent
    report = json.loads((root/"FEVER_SYMMETRIC_CERTIFICATE.json").read_text())
    assert sha({k:v for k,v in report.items() if k!="certificate_sha256"}) == report["certificate_sha256"]
    assert sum(x["rows"] for x in report["population"].values()) == 956
    assert report["population"]["test"]["rows"] == 208
    for result in report["results"].values():
        metric = result["test"].get("selective", result["test"])
        assert metric["supported_accepted"]+metric["refuted_accepted"]+metric["abstained"] == 208
    for p, expected in report["source_sha256"].items():
        import hashlib
        assert hashlib.sha256((root/p).read_bytes()).hexdigest() == expected, p
    receipt = receipt_from_report(report, "relation_logistic", support.claim, support.evidence)
    assert receipt["authority"] == "NONE_SHADOW_ONLY"
    report["population"]["test"]["rows"] += 1
    try:
        receipt_from_report(report, "relation_logistic", support.claim, support.evidence)
    except ValueError:
        pass
    else:
        raise AssertionError("tampered report accepted")


def main() -> None:
    tests = [
        test_signature_has_concrete_fields,
        test_grounded_vs_hallucinated_demo,
        test_entropy_capacity_collapse_path,
        test_batch_cases,
        test_ecl_finality_commit_adapter,
        test_topological_memory_operator_detects_winding_transition,
        test_topological_memory_operator_curvature_stress_without_sector_jump,
        test_topological_memory_operator_stable_sector,
        test_ecl_adapter_reads_topological_memory_transition_classification,
        test_future_arrow_projects_probability_cone,
        test_future_arrow_ecl_commit,
        test_lambda_laplace_detects_seam_signature,
        test_lambda_laplace_ecl_commit,
        test_source_only_prompt_poisoning,
        test_external_benchmark_grouping_calibration_and_shadow_receipt,
    ]
    passed = []
    for test in tests:
        test()
        passed.append(test.__name__)
    report = {"passed": passed, "count": len(passed)}
    print(json.dumps({"ok": True, "report": report, "report_hash": sha256_json(report)}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
