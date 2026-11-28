"""Deterministic Flagsmith experiment trustworthiness analyzer."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from app.connectors.flagsmith import FlagsmithBundle
from app.engine.statistics import (
    compute_srm_test,
    estimate_required_sample_per_arm,
    two_proportion_z_test,
    wilson_confidence_interval,
)
from app.schemas.api_schemas import (
    ConfigChangeCorrelation,
    EvidenceItem,
    Finding,
    InvestigationStep,
    RecommendedAction,
    RiskLevel,
    TrustVerdict,
    VariantSummary,
)

SEVERITY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


@dataclass
class AnalysisOutput:
    trust_verdict: TrustVerdict
    risk_level: RiskLevel
    evidence_completeness_score: float
    headline: str
    variants: list[VariantSummary]
    findings: list[Finding]
    evidence_catalog: list[EvidenceItem]
    config_correlations: list[ConfigChangeCorrelation]
    unknowns_and_gaps: list[str]
    recommendations: list[RecommendedAction]
    statistical_summary: dict[str, Any]
    steps: list[InvestigationStep]
    retrieved_sources: list[str]
    unavailable_sources: list[str]


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        cleaned = ts.replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _short_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _compute_evidence_completeness(
    has_variants: bool,
    has_expected_weights: bool,
    exposures_available: bool,
    has_metrics_and_results: bool,
    has_history_context: bool,
    has_freshness_timestamp: bool,
) -> float:
    """Compute a deterministic [0.0, 1.0] fraction of expected evidence sources retrieved.

    This score measures data/telemetry coverage — NOT a calibrated probability that
    a verdict or hypothesis is true.
    """
    score = 0.0
    if has_variants:
        score += 0.20
    if has_expected_weights:
        score += 0.15
    if exposures_available:
        score += 0.20
    if has_metrics_and_results:
        score += 0.20
    if has_history_context:
        score += 0.15
    if has_freshness_timestamp:
        score += 0.10
    return round(min(1.0, max(0.0, score)), 2)


def analyze_experiment_bundle(bundle: FlagsmithBundle) -> AnalysisOutput:
    """Run all deterministic trustworthiness checks on retrieved Flagsmith data."""
    detail = bundle.experiment_detail
    now = datetime.now(timezone.utc)
    is_demo = detail.source_mode == "demo"
    input_source_kind = "simulated_fixture" if is_demo else "live_flagsmith_api"

    findings: list[Finding] = []
    evidence_catalog: list[EvidenceItem] = []
    unknowns: list[str] = list(detail.unavailable_sources)
    steps: list[InvestigationStep] = []

    def source_origin(path_suffix: str) -> str:
        if is_demo:
            return f"demo-fixture://{detail.id}/{path_suffix}"
        if path_suffix.startswith("/"):
            return path_suffix
        return f"/api/v1/environments/{detail.environment_key}/experiments/{detail.id}/{path_suffix}"

    def local_origin(check_name: str) -> str:
        input_tag = "simulated_fixture" if is_demo else "live_flagsmith_api"
        return f"local-engine://{check_name} (input: {input_tag})"

    def add_evidence(
        source: str,
        source_kind: str,
        endpoint: str,
        summary: str,
        timestamp: str | None = None,
        excerpt: Any = None,
    ) -> EvidenceItem:
        item = EvidenceItem(
            id=_short_id("ev"),
            source=source,
            source_kind=source_kind,  # type: ignore[arg-type]
            endpoint_or_origin=endpoint,
            timestamp=timestamp,
            summary=summary,
            raw_excerpt=excerpt,
        )
        evidence_catalog.append(item)
        return item

    # Step 1: Experiment & Feature Configuration Inspection (honest Demo vs Live labeling)
    retrieved_sources = list(bundle.retrieved_sources or detail.retrieved_sources)
    unavailable_sources = list(bundle.unavailable_sources or detail.unavailable_sources)
    if is_demo:
        steps.append(
            InvestigationStep(
                step_key="retrieve_flagsmith_context",
                label="Load simulated Flagsmith demo fixture",
                status="completed",
                detail=(
                    f"Loaded {len(retrieved_sources)} simulated fixture section(s) for '{detail.id}'; "
                    "no live Flagsmith API requests were made."
                ),
                duration_ms=12,
            )
        )
    else:
        steps.append(
            InvestigationStep(
                step_key="retrieve_flagsmith_context",
                label="Retrieve live Flagsmith experiment, feature & audit context",
                status="completed" if not unavailable_sources else "warning",
                detail=(
                    f"Retrieved {len(retrieved_sources)} live source(s) across {len(bundle.endpoints_queried)} "
                    f"Flagsmith endpoint(s); {len(unavailable_sources)} optional source(s) unavailable."
                ),
                duration_ms=42,
            )
        )

    # Enrich variants with Wilson 95% confidence intervals
    enriched_variants: list[VariantSummary] = []
    for v in detail.variants:
        ci = (
            wilson_confidence_interval(v.conversions, v.actual_exposures)
            if v.conversions is not None and v.actual_exposures is not None
            else None
        )
        enriched_variants.append(
            v.model_copy(update={"ci_low": ci[0], "ci_high": ci[1]} if ci else {})
        )

    # 1. Check Missing / Unavailable Core Data
    if not enriched_variants:
        ev = add_evidence(
            f"{input_source_kind}:experiment_metadata",
            input_source_kind,
            source_origin(""),
            "Experiment returned zero variant definitions.",
            timestamp=detail.updated_at,
            excerpt=bundle.raw_experiment,
        )
        findings.append(
            Finding(
                id=_short_id("fnd"),
                finding_type="MISSING_VARIANT_DATA",
                severity="critical",
                title="No experiment variants available",
                description="Experiment payload did not contain multivariate variant definitions.",
                epistemic_status="INSUFFICIENT_DATA",
                signal_strength="STRONG",
                signal_basis="Missing required variant schema fields",
                timestamp=detail.updated_at,
                evidence_source=ev.source,
                evidence=[ev],
            )
        )
        unknowns.append("Variant allocation and exposure data cannot be evaluated without variant definitions.")

    exposures_available = all(v.actual_exposures is not None for v in enriched_variants) and bool(enriched_variants)
    conversions_available = all(v.conversions is not None for v in enriched_variants) and bool(enriched_variants)

    if not exposures_available:
        ev = add_evidence(
            f"{input_source_kind}:experiment_exposures",
            input_source_kind,
            source_origin("exposures/"),
            "Exposure counts are missing for one or more variants.",
            timestamp=detail.updated_at,
            excerpt=bundle.raw_exposures,
        )
        findings.append(
            Finding(
                id=_short_id("fnd"),
                finding_type="MISSING_EXPOSURES",
                severity="high",
                title="Exposure telemetry unavailable",
                description=(
                    "Variant exposure counts are missing or not yet computed by the warehouse pipeline. "
                    "Traffic distribution and sample size cannot be verified."
                ),
                epistemic_status="INSUFFICIENT_DATA",
                signal_strength="STRONG",
                signal_basis="Missing variant exposure counts",
                timestamp=detail.updated_at,
                evidence_source=ev.source,
                evidence=[ev],
            )
        )
        unknowns.append("Sample Ratio Mismatch and statistical power cannot be computed until exposures exist.")

    # 2. Traffic Distribution Imbalance (SRM)
    srm_result = None
    has_expected_weights = bool(enriched_variants) and all(
        v.expected_weight_pct is not None and v.expected_weight_pct > 0 for v in enriched_variants
    )
    if exposures_available:
        obs = [int(v.actual_exposures or 0) for v in enriched_variants]
        weights = [v.expected_weight_pct for v in enriched_variants]
        if has_expected_weights:
            srm_result = compute_srm_test(obs, [float(w) for w in weights if w is not None], alpha=0.01)
            if srm_result:
                split_desc = ", ".join(
                    f"{v.name}: {v.actual_exposures:,} ({v.actual_share_pct}% vs expected {v.expected_weight_pct}%)"
                    for v in enriched_variants
                )
                ev = add_evidence(
                    "local_computation:srm_chi_square_test",
                    "local_computation",
                    local_origin("srm_chi_square_test"),
                    f"Chi-square={srm_result.chi2_statistic}, df={srm_result.degrees_of_freedom}, p={srm_result.p_value_display}; {split_desc}",
                    timestamp=detail.updated_at,
                    excerpt={
                        "input_mode": detail.source_mode,
                        "observed": obs,
                        "expected_weights_pct": weights,
                        "chi2": srm_result.chi2_statistic,
                        "degrees_of_freedom": srm_result.degrees_of_freedom,
                        "p_value": srm_result.p_value,
                        "p_value_log10": srm_result.p_value_log10,
                        "p_value_display": srm_result.p_value_display,
                    },
                )
                if srm_result.is_imbalanced:
                    sev = "critical" if srm_result.p_value < 0.001 else "high"
                    findings.append(
                        Finding(
                            id=_short_id("fnd"),
                            finding_type="TRAFFIC_IMBALANCE_SRM",
                            severity=sev,
                            title="Severe traffic distribution imbalance (Sample Ratio Mismatch)",
                            description=(
                                f"Observed variant exposures deviate significantly from expected Flagsmith weights "
                                f"(Chi-square={srm_result.chi2_statistic}, df={srm_result.degrees_of_freedom}, "
                                f"p={srm_result.p_value_display}, max share deviation {srm_result.max_deviation_pct}%). "
                                "When SRM is present, conversion rate differences and confidence intervals reflect biased sampling and cannot support a winner call."
                            ),
                            epistemic_status="CONFIRMED_FACT",
                            signal_strength="STRONG",
                            signal_basis=f"Chi-square goodness-of-fit test (p={srm_result.p_value_display})",
                            timestamp=detail.updated_at,
                            evidence_source=ev.source,
                            evidence=[ev],
                            metrics_involved=["exposures"],
                        )
                    )
        else:
            unknowns.append("Expected multivariate allocation weights were not returned; SRM test skipped.")

    steps.append(
        InvestigationStep(
            step_key="traffic_srm_check",
            label="Verify traffic allocation & Sample Ratio Mismatch (Chi-square)",
            status="completed" if srm_result else "unavailable",
            detail=(
                f"Local Chi-square SRM test: chi2={srm_result.chi2_statistic}, p={srm_result.p_value_display} "
                f"({'IMBALANCED' if srm_result.is_imbalanced else 'BALANCED'})"
                if srm_result
                else "Skipped due to missing exposures or allocation weights."
            ),
            duration_ms=18,
        )
    )

    # 3. Insufficient Sample Size & Statistical Significance Check
    total_exposures = sum(int(v.actual_exposures or 0) for v in enriched_variants) if exposures_available else 0
    total_conversions = sum(int(v.conversions or 0) for v in enriched_variants) if conversions_available else 0
    control_v = next((v for v in enriched_variants if v.is_control), enriched_variants[0] if enriched_variants else None)
    best_treatment = None
    best_z_test = None
    required_per_arm = None

    if exposures_available and conversions_available and control_v:
        baseline_rate = (control_v.conversions or 0) / max(1, control_v.actual_exposures or 1)
        required_per_arm = estimate_required_sample_per_arm(baseline_rate, relative_mde=0.15)
        min_arm_exposures = min(int(v.actual_exposures or 0) for v in enriched_variants)

        treatments = [v for v in enriched_variants if v.variant_id != control_v.variant_id]
        if treatments:
            best_treatment = max(treatments, key=lambda v: v.conversion_rate or 0.0)
            best_z_test = two_proportion_z_test(
                control_conv=int(control_v.conversions or 0),
                control_n=int(control_v.actual_exposures or 1),
                variant_conv=int(best_treatment.conversions or 0),
                variant_n=int(best_treatment.actual_exposures or 1),
                alpha=0.05 if len(enriched_variants) == 2 else 0.05 / max(1, len(enriched_variants) * (len(enriched_variants) - 1) // 2),
            )

        if min_arm_exposures < 500 or total_conversions < 30 or min_arm_exposures < int(required_per_arm * 0.5):
            ev = add_evidence(
                "local_computation:sample_power_analysis",
                "local_computation",
                local_origin("sample_power_analysis"),
                (
                    f"Min arm exposures={min_arm_exposures}, total conversions={total_conversions}, "
                    f"estimated minimum per arm for 15% MDE (80% power)={required_per_arm}."
                ),
                timestamp=detail.updated_at,
                excerpt={
                    "input_mode": detail.source_mode,
                    "min_arm_exposures": min_arm_exposures,
                    "total_exposures": total_exposures,
                    "total_conversions": total_conversions,
                    "estimated_required_per_arm": required_per_arm,
                },
            )
            findings.append(
                Finding(
                    id=_short_id("fnd"),
                    finding_type="INSUFFICIENT_SAMPLE_SIZE",
                    severity="high" if min_arm_exposures < 300 or total_conversions < 25 else "medium",
                    title="Insufficient sample size for reliable decision",
                    description=(
                        f"Smallest variant arm has {min_arm_exposures} exposures ({total_conversions} total conversions). "
                        f"To detect a 15% relative lift at 80% power from baseline {baseline_rate * 100:.2f}%, "
                        f"roughly {required_per_arm:,} exposures per arm are recommended. Apparent lift may be sampling noise."
                    ),
                    epistemic_status="CONFIRMED_FACT",
                    signal_strength="STRONG",
                    signal_basis="Two-arm 80%-power sample size threshold",
                    timestamp=detail.updated_at,
                    evidence_source=ev.source,
                    evidence=[ev],
                    metrics_involved=["exposures", "conversions"],
                )
            )

    # 4. Missing or Silent Metrics
    if not detail.metrics:
        ev = add_evidence(
            f"{input_source_kind}:metrics",
            input_source_kind,
            source_origin(""),
            "No metrics are attached to this experiment.",
            timestamp=detail.updated_at,
            excerpt=bundle.raw_experiment,
        )
        findings.append(
            Finding(
                id=_short_id("fnd"),
                finding_type="MISSING_METRICS",
                severity="high",
                title="No experiment metrics defined",
                description="This experiment has zero attached conversion or guardrail metrics.",
                epistemic_status="CONFIRMED_FACT",
                signal_strength="STRONG",
                signal_basis="Empty experiment metrics list",
                timestamp=detail.updated_at,
                evidence_source=ev.source,
                evidence=[ev],
            )
        )
    else:
        silent_metrics = [m for m in detail.metrics if not m.has_data or (m.total_events == 0)]
        if silent_metrics and total_exposures > 0:
            names = ", ".join(m.name for m in silent_metrics)
            ev = add_evidence(
                "local_computation:metric_telemetry_check",
                "local_computation",
                local_origin("metric_telemetry_check"),
                f"Silent metric(s) with 0 events despite {total_exposures:,} exposures: {names}",
                timestamp=detail.updated_at,
                excerpt=[m.model_dump() for m in silent_metrics],
            )
            findings.append(
                Finding(
                    id=_short_id("fnd"),
                    finding_type="SILENT_METRIC",
                    severity="high",
                    title=f"Silent metric detected: {names}",
                    description=(
                        f"Metric(s) [{names}] recorded 0 events while the experiment logged {total_exposures:,} exposures. "
                        "This indicates broken SDK event tracking, wrong event_name mapping, or warehouse sync lag."
                    ),
                    epistemic_status="CONFIRMED_FACT",
                    signal_strength="STRONG",
                    signal_basis="Zero metric events with active exposures",
                    timestamp=detail.updated_at,
                    evidence_source=ev.source,
                    evidence=[ev],
                    metrics_involved=[m.name for m in silent_metrics],
                )
            )

    # 5. Suspicious Exposure Patterns
    spike_meta = (detail.raw_metadata or {}).get("suspicious_exposure_spike")
    if isinstance(spike_meta, dict) and spike_meta.get("detected"):
        ev = add_evidence(
            f"{input_source_kind}:exposure_timeseries",
            input_source_kind,
            source_origin("exposures/"),
            str(spike_meta.get("detail") or "Anomalous exposure spike detected."),
            timestamp=spike_meta.get("window_start"),
            excerpt=spike_meta,
        )
        findings.append(
            Finding(
                id=_short_id("fnd"),
                finding_type="SUSPICIOUS_EXPOSURE_PATTERN",
                severity="high",
                title="Suspicious variant exposure spike window",
                description=str(spike_meta.get("detail")),
                epistemic_status="CONFIRMED_FACT",
                signal_strength="STRONG",
                signal_basis="Observed exposure window distribution anomaly",
                timestamp=spike_meta.get("window_start"),
                evidence_source=ev.source,
                evidence=[ev],
                metrics_involved=["exposures"],
            )
        )
    elif exposures_available and any((v.actual_exposures or 0) == 0 for v in enriched_variants) and total_exposures > 0:
        zero_arms = [v.name for v in enriched_variants if (v.actual_exposures or 0) == 0]
        ev = add_evidence(
            "local_computation:exposure_distribution_check",
            "local_computation",
            local_origin("exposure_distribution_check"),
            f"Zero exposures recorded for arm(s): {', '.join(zero_arms)}",
            timestamp=detail.updated_at,
            excerpt={"zero_exposure_arms": zero_arms, "total_exposures": total_exposures},
        )
        findings.append(
            Finding(
                id=_short_id("fnd"),
                finding_type="SUSPICIOUS_EXPOSURE_PATTERN",
                severity="critical",
                title="One or more experiment arms received zero exposures",
                description=f"Arm(s) [{', '.join(zero_arms)}] have 0 exposures while other arms received traffic.",
                epistemic_status="CONFIRMED_FACT",
                signal_strength="STRONG",
                signal_basis="Zero-exposure arm check",
                timestamp=detail.updated_at,
                evidence_source=ev.source,
                evidence=[ev],
            )
        )

    # 6. Multi-Variant Experiment Caution
    if len(enriched_variants) >= 3:
        k = len(enriched_variants)
        comparisons = k * (k - 1) // 2
        bonferroni_alpha = round(0.05 / comparisons, 4)
        ev = add_evidence(
            "local_computation:multivariant_risk_check",
            "local_computation",
            local_origin("multivariant_risk_check"),
            f"{k} variants create {comparisons} pairwise comparisons; unadjusted alpha=0.05 inflates family-wise false positive rate.",
            timestamp=detail.updated_at,
            excerpt={"arm_count": k, "pairwise_comparisons": comparisons, "bonferroni_alpha": bonferroni_alpha},
        )
        findings.append(
            Finding(
                id=_short_id("fnd"),
                finding_type="MULTI_VARIANT_CAUTION",
                severity="medium",
                title=f"Multi-variant false-positive caution ({k} arms)",
                description=(
                    f"Testing {k} arms simultaneously yields {comparisons} pairwise comparisons, increasing false-positive risk "
                    f"and diluting per-arm sample size. Apply multiple-testing correction (Bonferroni threshold p < {bonferroni_alpha})."
                ),
                epistemic_status="HEURISTIC",
                signal_strength="MODERATE",
                signal_basis=f"Pairwise family-wise error adjustment ({comparisons} pairs)",
                timestamp=detail.updated_at,
                evidence_source=ev.source,
                evidence=[ev],
            )
        )

    # 7. Stale or Incomplete Experiment Data
    latest_ts: datetime | None = None
    for m in detail.metrics:
        dt = _parse_iso(m.last_event_at)
        if dt and (latest_ts is None or dt > latest_ts):
            latest_ts = dt
    if latest_ts is None:
        latest_ts = _parse_iso(detail.updated_at)

    if latest_ts is not None and detail.status.lower() == "running":
        age_hours = (now - latest_ts).total_seconds() / 3600.0
        if age_hours > 72.0:
            ev = add_evidence(
                "local_computation:freshness_check",
                "local_computation",
                local_origin("freshness_check"),
                f"Latest telemetry timestamp is {latest_ts.isoformat()} ({age_hours / 24.0:.1f} days old) while status is 'running'.",
                timestamp=latest_ts.isoformat(),
                excerpt={"latest_event_at": latest_ts.isoformat(), "age_hours": round(age_hours, 1), "status": detail.status},
            )
            findings.append(
                Finding(
                    id=_short_id("fnd"),
                    finding_type="STALE_EXPERIMENT_DATA",
                    severity="high" if age_hours > 168.0 else "medium",
                    title=f"Stale experiment telemetry ({age_hours / 24.0:.1f} days since last event)",
                    description=(
                        f"Experiment status is '{detail.status}', but the most recent recorded event is {age_hours / 24.0:.1f} days old. "
                        "Results may reflect an abandoned flag, paused warehouse sync, or broken event ingestion."
                    ),
                    epistemic_status="CONFIRMED_FACT",
                    signal_strength="STRONG",
                    signal_basis="Telemetry timestamp staleness (>72h)",
                    timestamp=latest_ts.isoformat(),
                    evidence_source=ev.source,
                    evidence=[ev],
                )
            )

    steps.append(
        InvestigationStep(
            step_key="telemetry_and_stats_checks",
            label="Evaluate sample power, silent metrics, multi-variant risk & freshness",
            status="completed",
            detail=f"Completed local deterministic checks; identified {len(findings)} finding(s) so far.",
            duration_ms=24,
        )
    )

    # 8. Feature Configuration Changes & Audit History Correlation
    correlations: list[ConfigChangeCorrelation] = []
    started_dt = _parse_iso(detail.started_at)
    anomaly_dt = _parse_iso(spike_meta.get("window_start")) if isinstance(spike_meta, dict) else None
    feature_name_lower = (detail.feature_name or "").lower()

    history_records = list(detail.audit_events)
    if not history_records and detail.feature_versions:
        history_records = [
            {
                "id": v.get("uuid") or f"ver-{idx}",
                "created_date": v.get("published_at"),
                "author": "feature_versioning",
                "related_object_type": "EF_VERSION",
                "log": v.get("change_summary") or "Feature version published",
            }
            for idx, v in enumerate(detail.feature_versions)
        ]

    relevant_audits = []
    for aud in history_records:
        log_msg = str(aud.get("log") or aud.get("change_summary") or "")
        if not feature_name_lower or feature_name_lower in log_msg.lower() or len(history_records) <= 10:
            relevant_audits.append(aud)

    mid_experiment_changes: list[ConfigChangeCorrelation] = []
    for idx, aud in enumerate(relevant_audits):
        ts_str = aud.get("created_date") or aud.get("published_at")
        aud_dt = _parse_iso(ts_str)
        log_msg = str(aud.get("log") or aud.get("change_summary") or "Configuration change logged")
        author_obj = aud.get("author")
        actor = author_obj.get("email") if isinstance(author_obj, dict) else str(author_obj or "unknown")

        temporal: str = "unknown"
        if aud_dt and started_dt:
            elapsed_since_start = (aud_dt - started_dt).total_seconds()
            if anomaly_dt and elapsed_since_start > 300 and aud_dt <= anomaly_dt + timedelta(seconds=5):
                temporal = "before_anomaly"
            elif elapsed_since_start > 300:
                temporal = "during_experiment"

        lower_msg = log_msg.lower()
        is_launch_event = (
            lower_msg.startswith("started ")
            or lower_msg.startswith("launched ")
            or (lower_msg.startswith("published ") and "initial" in lower_msg)
        )
        is_routing_change = (not is_launch_event) and any(
            kw in lower_msg for kw in ("override", "split", "percentage", "allocation", "weight", "segment")
        )
        if temporal in ("before_anomaly", "during_experiment") and is_routing_change:
            assessment = (
                "Occurred during the running experiment and modified traffic routing/weights. "
                "Temporally precedes/coincides with observed traffic skew; strong candidate contributor, "
                "though SDK caching/segment matching logs would be required for 100% causal proof."
            )
            corr = ConfigChangeCorrelation(
                event_id=str(aud.get("id") or f"aud-{idx}"),
                timestamp=ts_str,
                actor=actor,
                log_message=log_msg,
                related_object_type=str(aud.get("related_object_type") or "FEATURE_STATE"),
                temporal_relation=temporal,  # type: ignore[arg-type]
                correlation_assessment=assessment,
                is_causal_proven=False,
            )
            mid_experiment_changes.append(corr)
            correlations.append(corr)
        else:
            correlations.append(
                ConfigChangeCorrelation(
                    event_id=str(aud.get("id") or f"aud-{idx}"),
                    timestamp=ts_str,
                    actor=actor,
                    log_message=log_msg,
                    related_object_type=str(aud.get("related_object_type") or "FEATURE_STATE"),
                    temporal_relation=temporal,  # type: ignore[arg-type]
                    correlation_assessment="Logged around experiment lifecycle; no direct mid-experiment routing distortion indicated.",
                    is_causal_proven=False,
                )
            )

    if mid_experiment_changes:
        first_change_ts = mid_experiment_changes[0].timestamp or detail.updated_at
        ev = add_evidence(
            f"{input_source_kind}:audit_history",
            input_source_kind,
            source_origin("audit/") if is_demo else "/api/v1/audit/",
            f"Found {len(mid_experiment_changes)} mid-experiment configuration/routing change(s) in audit history.",
            timestamp=first_change_ts,
            excerpt=[c.model_dump() for c in mid_experiment_changes],
        )
        findings.append(
            Finding(
                id=_short_id("fnd"),
                finding_type="CONFIG_CHANGE_CORRELATION",
                severity="high",
                title="Mid-experiment Flagsmith configuration change detected",
                description=(
                    f"Audit history records {len(mid_experiment_changes)} routing or segment-override change(s) on feature "
                    f"'{detail.feature_name or detail.feature_id}' after the experiment started. "
                    "Changes to overrides or percentage splits during an active test contaminate randomization."
                ),
                epistemic_status="POSSIBLE_EXPLANATION" if not srm_result or not srm_result.is_imbalanced else "CONFIRMED_FACT",
                signal_strength="MODERATE" if not srm_result or not srm_result.is_imbalanced else "STRONG",
                signal_basis="Temporal alignment between audit override event and exposure window",
                timestamp=first_change_ts,
                evidence_source=ev.source,
                evidence=[ev],
                metrics_involved=["exposures", "feature_config"],
            )
        )
    elif not detail.audit_events and not detail.feature_versions:
        unknowns.append(
            "Audit history and feature version records were empty or unavailable; "
            "mid-experiment configuration edits cannot be ruled out."
        )

    steps.append(
        InvestigationStep(
            step_key="config_audit_correlation",
            label="Correlate feature versions & audit history",
            status="completed" if (detail.audit_events or detail.feature_versions) else "unavailable",
            detail=(
                f"Inspected {len(relevant_audits)} audit/history event(s) and {len(detail.feature_versions)} feature version(s)."
            ),
            duration_ms=21,
        )
    )

    # Evidence completeness score (strictly data coverage, never calibrated probability)
    evidence_completeness_score = _compute_evidence_completeness(
        has_variants=bool(enriched_variants),
        has_expected_weights=has_expected_weights,
        exposures_available=exposures_available,
        has_metrics_and_results=bool(detail.metrics) and conversions_available,
        has_history_context=bool(detail.audit_events or detail.feature_versions),
        has_freshness_timestamp=latest_ts is not None,
    )

    # Determine Trust Verdict and Risk Level
    max_sev = max((SEVERITY_RANK[f.severity] for f in findings), default=0)
    has_insufficient = any(f.epistemic_status == "INSUFFICIENT_DATA" for f in findings) or not exposures_available or not conversions_available
    has_srm = any(f.finding_type == "TRAFFIC_IMBALANCE_SRM" for f in findings)
    has_silent = any(f.finding_type == "SILENT_METRIC" for f in findings)
    has_underpowered = any(f.finding_type == "INSUFFICIENT_SAMPLE_SIZE" for f in findings)
    has_stale = any(f.finding_type == "STALE_EXPERIMENT_DATA" for f in findings)

    if not enriched_variants or (not exposures_available and not conversions_available):
        trust_verdict: TrustVerdict = "INSUFFICIENT_DATA"
        risk_level: RiskLevel = "UNKNOWN"
        headline = "Insufficient telemetry to evaluate experiment trustworthiness."
    elif has_srm or has_silent or max_sev >= 4:
        trust_verdict = "UNRELIABLE"
        risk_level = "CRITICAL" if max_sev == 4 else "HIGH"
        headline = "Do NOT ship a winner yet — critical trustworthiness anomalies compromise these results."
    elif has_insufficient or has_underpowered or has_stale or max_sev >= 2:
        trust_verdict = "CAUTION"
        risk_level = "HIGH" if has_underpowered and best_z_test and best_z_test.is_significant_at_alpha else "MEDIUM"
        headline = "Proceed with caution — statistical power, freshness, or multi-arm caveats remain unresolved."
    else:
        if best_z_test and best_z_test.is_significant_at_alpha:
            trust_verdict = "TRUSTWORTHY"
            risk_level = "LOW"
            headline = (
                f"Results appear trustworthy: balanced allocation, adequate sample power, and statistically "
                f"significant lift ({best_z_test.relative_lift_pct:+}%, p={best_z_test.p_value_display})."
                if best_z_test.relative_lift_pct is not None
                else "Results appear trustworthy with balanced allocation and sufficient statistical power."
            )
            ev = add_evidence(
                "local_computation:statistical_significance_check",
                "local_computation",
                local_origin("two_proportion_z_test"),
                (
                    f"Two-proportion z-test: z={best_z_test.z_statistic}, p={best_z_test.p_value_display}, "
                    f"relative lift={best_z_test.relative_lift_pct}%."
                ),
                timestamp=detail.updated_at,
                excerpt={
                    "control": control_v.name if control_v else None,
                    "challenger": best_treatment.name if best_treatment else None,
                    "z_statistic": best_z_test.z_statistic,
                    "p_value": best_z_test.p_value,
                    "p_value_display": best_z_test.p_value_display,
                    "relative_lift_pct": best_z_test.relative_lift_pct,
                },
            )
            findings.append(
                Finding(
                    id=_short_id("fnd"),
                    finding_type="HEALTHY_STATISTICAL_RESULT",
                    severity="info",
                    title="Balanced exposure and statistically significant lift verified",
                    description=(
                        f"Traffic allocation passed SRM check (p={srm_result.p_value_display}) and {best_treatment.name} "
                        f"outperforms {control_v.name} (z={best_z_test.z_statistic}, p={best_z_test.p_value_display})."
                    )
                    if srm_result and best_treatment and control_v
                    else "Experiment checks passed without material anomalies.",
                    epistemic_status="CONFIRMED_FACT",
                    signal_strength="STRONG",
                    signal_basis=f"Balanced SRM + two-proportion z-test (p={best_z_test.p_value_display})",
                    timestamp=detail.updated_at,
                    evidence_source=ev.source,
                    evidence=[ev],
                )
            )
        else:
            trust_verdict = "CAUTION"
            risk_level = "LOW"
            headline = "Telemetry is healthy, but observed difference between variants is not yet statistically conclusive."

    # Build Safe Recommendations (with explicit human-approval eligibility)
    recommendations: list[RecommendedAction] = []
    is_running = detail.status.lower() == "running"

    if trust_verdict == "UNRELIABLE" and is_running:
        recommendations.append(
            RecommendedAction(
                id=_short_id("rec"),
                action_type="pause_experiment",
                title="Pause running experiment in Flagsmith",
                reasoning="Prevents further polluted exposures while traffic skew or silent metric instrumentation is investigated.",
                expected_impact="Stops new users from entering biased variant buckets and preserves audit trail.",
                risk_note="Reversible lifecycle transition in Flagsmith; requires human approval before execution.",
                supported_for_execution=True,
                approval_status="pending",
            )
        )
    if trust_verdict == "TRUSTWORTHY" and is_running:
        recommendations.append(
            RecommendedAction(
                id=_short_id("rec"),
                action_type="complete_experiment",
                title="Mark experiment as completed in Flagsmith",
                reasoning="All trustworthiness checks passed and sample power is sufficient to conclude the test.",
                expected_impact="Locks final experiment state before rolling out winning feature variant.",
                risk_note="Requires human approval; does not auto-promote feature weights without separate release.",
                supported_for_execution=True,
                approval_status="pending",
            )
        )
    if has_silent:
        recommendations.append(
            RecommendedAction(
                id=_short_id("rec"),
                action_type="investigate_sdk_instrumentation",
                title="Audit Flagsmith SDK event tracking & warehouse metric mapping",
                reasoning="One or more attached metrics logged 0 events despite active variant exposures.",
                expected_impact="Restores missing conversion/revenue telemetry before making product decisions.",
                risk_note="Proposal-only diagnostic action (no Flagsmith write endpoint exists for client SDK instrumentation).",
                supported_for_execution=False,
                approval_status="proposal_only",
            )
        )
    if has_underpowered:
        recommendations.append(
            RecommendedAction(
                id=_short_id("rec"),
                action_type="extend_runtime",
                title=f"Continue collecting exposures (target ~{required_per_arm or 2000:,} per arm)",
                reasoning="Current sample size cannot reliably distinguish true lift from random variance.",
                expected_impact="Reduces false-positive risk from early peeking.",
                risk_note="Proposal-only guidance; keep experiment running without modifying allocation.",
                supported_for_execution=False,
                approval_status="proposal_only",
            )
        )
    if has_stale and is_running:
        recommendations.append(
            RecommendedAction(
                id=_short_id("rec"),
                action_type="verify_warehouse_sync",
                title="Verify warehouse sync & pause stale experiment if abandoned",
                reasoning="Telemetry has been inactive for >72h while the experiment remains marked running.",
                expected_impact="Prevents stale results from being mistaken for live performance.",
                risk_note="Pausing is supported via Flagsmith Management API upon explicit approval.",
                supported_for_execution=True,
                approval_status="pending",
            )
        )

    if not recommendations:
        recommendations.append(
            RecommendedAction(
                id=_short_id("rec"),
                action_type="monitor_experiment",
                title="Continue monitoring experiment telemetry",
                reasoning="No immediate destructive intervention required; resolve any listed data gaps.",
                expected_impact="Maintains experimental integrity until sufficient evidence accumulates.",
                risk_note="Proposal-only observation.",
                supported_for_execution=False,
                approval_status="proposal_only",
            )
        )

    statistical_summary = {
        "total_exposures": total_exposures,
        "total_conversions": total_conversions,
        "srm": {
            "chi2_statistic": srm_result.chi2_statistic,
            "degrees_of_freedom": srm_result.degrees_of_freedom,
            "p_value": srm_result.p_value,
            "p_value_log10": srm_result.p_value_log10,
            "p_value_display": srm_result.p_value_display,
            "is_imbalanced": srm_result.is_imbalanced,
            "max_deviation_pct": srm_result.max_deviation_pct,
        }
        if srm_result
        else None,
        "two_proportion_test": {
            "control": control_v.name if control_v else None,
            "challenger": best_treatment.name if best_treatment else None,
            "z_statistic": best_z_test.z_statistic,
            "p_value": best_z_test.p_value,
            "p_value_log10": best_z_test.p_value_log10,
            "p_value_display": best_z_test.p_value_display,
            "relative_lift_pct": best_z_test.relative_lift_pct,
            "absolute_diff_pct": best_z_test.absolute_diff_pct,
            "is_significant": best_z_test.is_significant_at_alpha,
        }
        if best_z_test
        else None,
        "estimated_required_per_arm": required_per_arm,
    }

    return AnalysisOutput(
        trust_verdict=trust_verdict,
        risk_level=risk_level,
        evidence_completeness_score=evidence_completeness_score,
        headline=headline,
        variants=enriched_variants,
        findings=findings,
        evidence_catalog=evidence_catalog,
        config_correlations=correlations,
        unknowns_and_gaps=unknowns,
        recommendations=recommendations,
        statistical_summary=statistical_summary,
        steps=steps,
        retrieved_sources=retrieved_sources,
        unavailable_sources=unavailable_sources,
    )
