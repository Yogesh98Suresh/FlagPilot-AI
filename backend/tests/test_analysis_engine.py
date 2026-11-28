"""Deterministic statistical and analysis engine tests."""

from app.connectors.demo_fixtures import get_demo_experiment_bundle, list_demo_experiments
from app.connectors.flagsmith import FlagsmithBundle
from app.engine.analyzer import analyze_experiment_bundle
from app.engine.statistics import (
    compute_srm_test,
    two_proportion_z_test,
    wilson_confidence_interval,
)
from app.schemas.api_schemas import ExperimentDetail, InvestigationResponse


def test_srm_statistics_accuracy_and_extreme_p_values():
    balanced = compute_srm_test([5010, 4990], [50.0, 50.0])
    assert balanced is not None
    assert balanced.is_imbalanced is False
    assert balanced.p_value > 0.5
    assert balanced.p_value_display != "0"

    # Extreme chi-square (1749.6711, df=1) that underflows IEEE-754 float64 exp(-x)
    skewed = compute_srm_test([10890, 5530], [50.0, 50.0])
    assert skewed is not None
    assert skewed.is_imbalanced is True
    assert skewed.p_value > 0.0
    assert -382.0 < skewed.p_value_log10 < -381.0
    assert skewed.p_value_display.endswith("e-382")
    assert skewed.p_value_display not in {"0", "0.0", "0.00e+00"}

    # Ultra-extreme chi-square (e.g., 200,000 vs 50,000)
    extreme = compute_srm_test([200000, 50000], [50.0, 50.0])
    assert extreme is not None
    assert extreme.p_value > 0.0
    assert extreme.p_value_log10 < -10000.0
    assert "e-" in extreme.p_value_display


def test_two_proportion_z_test_extreme_tail_never_zero():
    res = two_proportion_z_test(control_conv=100, control_n=10000, variant_conv=2500, variant_n=10000)
    assert res is not None
    assert res.p_value > 0.0
    assert res.p_value_log10 < -300.0
    assert "e-" in res.p_value_display


def test_wilson_ci_bounds():
    ci = wilson_confidence_interval(100, 1000)
    assert ci is not None
    assert 0.08 < ci[0] < 0.10 < ci[1] < 0.125


def test_analyzer_detects_srm_and_config_correlation_with_consistent_timeline():
    bundle = get_demo_experiment_bundle("exp-demo-srm-checkout")
    assert bundle.endpoints_queried == []
    out = analyze_experiment_bundle(bundle)
    assert out.trust_verdict == "UNRELIABLE"
    assert out.risk_level == "CRITICAL"
    assert out.evidence_completeness_score == 1.0

    types = {f.finding_type for f in out.findings}
    assert "TRAFFIC_IMBALANCE_SRM" in types
    assert "CONFIG_CHANGE_CORRELATION" in types
    assert len(out.config_correlations) >= 2
    assert all(c.is_causal_proven is False for c in out.config_correlations)

    # Mid-experiment override must precede anomaly and carry the override timestamp (not launch 96h ago)
    mid_changes = [c for c in out.config_correlations if c.temporal_relation == "before_anomaly"]
    assert len(mid_changes) == 1
    assert "mobile_safari_users" in mid_changes[0].log_message
    corr_finding = next(f for f in out.findings if f.finding_type == "CONFIG_CHANGE_CORRELATION")
    assert corr_finding.timestamp == mid_changes[0].timestamp

    # SRM description & evidence must never show p=0
    srm_finding = next(f for f in out.findings if f.finding_type == "TRAFFIC_IMBALANCE_SRM")
    assert "p=0," not in srm_finding.description
    assert "e-" in srm_finding.description

    # Every finding references real evidence in catalog & respects demo provenance
    catalog_ids = {e.id for e in out.evidence_catalog}
    for f in out.findings:
        assert len(f.evidence) >= 1
        assert all(ev.id in catalog_ids for ev in f.evidence)
    assert all(ev.source_kind != "live_flagsmith_api" for ev in out.evidence_catalog)
    assert all(not ev.endpoint_or_origin.startswith("/api/") for ev in out.evidence_catalog)
    assert "simulated" in out.steps[0].detail.lower()
    assert "no live flagsmith api" in out.steps[0].detail.lower()


def test_analyzer_detects_silent_metric():
    bundle = get_demo_experiment_bundle("exp-demo-silent-metric")
    out = analyze_experiment_bundle(bundle)
    assert out.trust_verdict == "UNRELIABLE"
    assert any(f.finding_type == "SILENT_METRIC" for f in out.findings)


def test_analyzer_detects_insufficient_sample_size_and_partial_completeness():
    bundle = get_demo_experiment_bundle("exp-demo-underpowered")
    out = analyze_experiment_bundle(bundle)
    assert out.trust_verdict == "CAUTION"
    assert any(f.finding_type == "INSUFFICIENT_SAMPLE_SIZE" for f in out.findings)
    # Underpowered demo fixture has no audit_events/feature_versions -> 0.85 completeness
    assert out.evidence_completeness_score == 0.85


def test_analyzer_detects_multivariant_and_stale_data():
    bundle = get_demo_experiment_bundle("exp-demo-multivariate-stale")
    out = analyze_experiment_bundle(bundle)
    types = {f.finding_type for f in out.findings}
    assert "MULTI_VARIANT_CAUTION" in types
    assert "STALE_EXPERIMENT_DATA" in types


def test_analyzer_verifies_healthy_winner():
    bundle = get_demo_experiment_bundle("exp-demo-healthy-winner")
    out = analyze_experiment_bundle(bundle)
    assert out.trust_verdict == "TRUSTWORTHY"
    assert out.risk_level == "LOW"
    assert out.evidence_completeness_score == 1.0
    assert out.statistical_summary["srm"]["is_imbalanced"] is False
    assert out.statistical_summary["two_proportion_test"]["is_significant"] is True


def test_analyzer_handles_missing_data_honestly():
    empty_detail = ExperimentDetail(
        id="exp-empty",
        name="Empty Experiment",
        environment_key="env-1",
        status="running",
        source_mode="live",
        unavailable_sources=["experiment_results (404)", "experiment_exposures (404)"],
    )
    bundle = FlagsmithBundle(experiment_detail=empty_detail)
    out = analyze_experiment_bundle(bundle)
    assert out.trust_verdict == "INSUFFICIENT_DATA"
    assert out.risk_level == "UNKNOWN"
    assert out.evidence_completeness_score == 0.0
    assert len(out.unknowns_and_gaps) >= 2


def test_demo_fixtures_internal_math_consistency():
    for summary in list_demo_experiments():
        bundle = get_demo_experiment_bundle(summary.id)
        detail = bundle.experiment_detail
        exp_sum = sum(v.actual_exposures or 0 for v in detail.variants)
        assert exp_sum == detail.total_exposures
        conv_sum = sum(v.conversions or 0 for v in detail.variants)
        assert detail.metrics[0].total_events == conv_sum


def test_legacy_investigation_payload_migration():
    legacy = {
        "id": "inv-legacy",
        "experiment_id": "exp-1",
        "experiment_name": "Legacy",
        "environment_key": "env",
        "source_mode": "demo",
        "trust_verdict": "CAUTION",
        "risk_level": "MEDIUM",
        "confidence_score": 0.74,
        "headline": "Legacy report",
        "created_at": "2026-01-01T00:00:00Z",
        "findings": [
            {
                "id": "f-1",
                "finding_type": "TEST",
                "severity": "medium",
                "title": "Legacy finding",
                "description": "Desc",
                "epistemic_status": "HEURISTIC",
                "confidence": 0.85,
                "evidence_source": "local",
            }
        ],
        "ai_explanation": {
            "provider": "none",
            "model": "deterministic",
            "status": "fallback_deterministic",
            "executive_summary": "Summary",
            "what_happened": "Details",
        },
    }
    parsed = InvestigationResponse.model_validate(legacy)
    assert parsed.evidence_completeness_score == 0.74
    assert parsed.findings[0].signal_strength == "MODERATE"
