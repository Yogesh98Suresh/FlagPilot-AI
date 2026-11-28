"""Clearly-labeled simulated Flagsmith scenarios for offline/hackathon demonstration.

All scenarios returned here set source_mode='demo' so users and UI always distinguish
simulated Flagsmith payloads from live Flagsmith Management API responses.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.connectors.flagsmith import FlagsmithBundle, FlagsmithConnectorError
from app.schemas.api_schemas import (
    ExperimentDetail,
    ExperimentSummary,
    MetricSummary,
    VariantSummary,
)


def _ago(base: datetime, hours: int, minutes: int = 0) -> str:
    return (base - timedelta(hours=hours, minutes=minutes)).isoformat()


def _demo_catalog() -> dict[str, dict[str, Any]]:
    now = datetime.now(timezone.utc)
    return {
        "exp-demo-srm-checkout": {
            "summary": ExperimentSummary(
                id="exp-demo-srm-checkout",
                name="One-Click Checkout Flow v3",
                feature_name="checkout_one_click_v3",
                feature_id="feat-401",
                environment_key="demo-prod-env",
                environment_name="Production (Demo Sandbox)",
                status="running",
                source_mode="demo",
                started_at=_ago(now, 96),
                updated_at=_ago(now, 1),
                variant_count=2,
                metric_count=2,
                total_exposures=16420,
                has_results=True,
                has_exposures=True,
                missing_data_reasons=[],
                scenario_tag="Traffic Imbalance + Config Change Correlation",
            ),
            "description": "Tests one-click checkout drawer against standard multi-step checkout.",
            "variants": [
                VariantSummary(
                    variant_id="var-control",
                    name="control (multi_step)",
                    expected_weight_pct=50.0,
                    actual_exposures=10890,
                    actual_share_pct=66.32,
                    conversions=980,
                    conversion_rate=0.089991,
                    flagsmith_win_probability=0.03,
                    is_control=True,
                ),
                VariantSummary(
                    variant_id="var-treatment",
                    name="treatment (one_click)",
                    expected_weight_pct=50.0,
                    actual_exposures=5530,
                    actual_share_pct=33.68,
                    conversions=619,
                    conversion_rate=0.111935,
                    flagsmith_win_probability=0.97,
                    is_control=False,
                ),
            ],
            "metrics": [
                MetricSummary(
                    metric_id="m-purchase",
                    name="Checkout Purchase Completed",
                    event_name="purchase_completed",
                    metric_type="conversion",
                    total_events=1599,
                    has_data=True,
                    last_event_at=_ago(now, 1),
                ),
                MetricSummary(
                    metric_id="m-cart-abandon",
                    name="Cart Abandonment Guardrail",
                    event_name="cart_abandoned",
                    metric_type="guardrail",
                    total_events=2140,
                    has_data=True,
                    last_event_at=_ago(now, 1),
                ),
            ],
            "feature_config": {
                "feature": {
                    "id": 401,
                    "name": "checkout_one_click_v3",
                    "type": "MULTIVARIATE",
                },
                "feature_states": [
                    {
                        "id": 9011,
                        "enabled": True,
                        "updated_at": _ago(now, 18),
                        "multivariate_feature_state_values": [
                            {"id": 1, "name": "control (multi_step)", "percentage_allocation": 50.0},
                            {"id": 2, "name": "treatment (one_click)", "percentage_allocation": 50.0},
                        ],
                    }
                ],
            },
            "feature_versions": [
                {
                    "uuid": "ver-001",
                    "published": True,
                    "published_at": _ago(now, 96),
                    "change_summary": "Initial 50/50 split published for experiment launch",
                },
                {
                    "uuid": "ver-002",
                    "published": True,
                    "published_at": _ago(now, 20, minutes=5),
                    "change_summary": "Segment override 'mobile_safari_users' routed 100% to control",
                },
                {
                    "uuid": "ver-003",
                    "published": True,
                    "published_at": _ago(now, 18),
                    "change_summary": "Removed mobile_safari_users override and restored 50/50 split",
                },
            ],
            "audit_events": [
                {
                    "id": "aud-8801",
                    "created_date": _ago(now, 96),
                    "author": {"email": "pm@flagpilot.demo"},
                    "related_object_type": "FEATURE_STATE",
                    "log": "Started experiment One-Click Checkout Flow v3 with 50/50 multivariate split on checkout_one_click_v3",
                },
                {
                    "id": "aud-8809",
                    "created_date": _ago(now, 20, minutes=5),
                    "author": {"email": "oncall-eng@flagpilot.demo"},
                    "related_object_type": "EF_VERSION",
                    "log": "Published segment override on checkout_one_click_v3 routing mobile_safari_users to control (100%)",
                },
                {
                    "id": "aud-8812",
                    "created_date": _ago(now, 18),
                    "author": {"email": "oncall-eng@flagpilot.demo"},
                    "related_object_type": "EF_VERSION",
                    "log": "Removed mobile_safari_users override on checkout_one_click_v3 and restored 50/50 split",
                },
            ],
            "suspicious_exposure_spike": {
                "detected": True,
                "window_start": _ago(now, 20),
                "window_end": _ago(now, 18),
                "detail": "Control received 91% of exposures during a 2-hour window starting 20h ago.",
            },
        },
        "exp-demo-silent-metric": {
            "summary": ExperimentSummary(
                id="exp-demo-silent-metric",
                name="AI Search Reranker v2",
                feature_name="ai_search_reranker_v2",
                feature_id="feat-402",
                environment_key="demo-prod-env",
                environment_name="Production (Demo Sandbox)",
                status="running",
                source_mode="demo",
                started_at=_ago(now, 72),
                updated_at=_ago(now, 2),
                variant_count=2,
                metric_count=2,
                total_exposures=8420,
                has_results=True,
                has_exposures=True,
                missing_data_reasons=["Secondary metric 'search_revenue_conversion' has 0 recorded events"],
                scenario_tag="Silent Metric + Instrumentation Gap",
            ),
            "description": "Evaluates neural reranker on search results page vs BM25 baseline.",
            "variants": [
                VariantSummary(
                    variant_id="var-bm25",
                    name="control (bm25)",
                    expected_weight_pct=50.0,
                    actual_exposures=4225,
                    actual_share_pct=50.18,
                    conversions=612,
                    conversion_rate=0.144852,
                    flagsmith_win_probability=0.51,
                    is_control=True,
                ),
                VariantSummary(
                    variant_id="var-neural",
                    name="treatment (neural_v2)",
                    expected_weight_pct=50.0,
                    actual_exposures=4195,
                    actual_share_pct=49.82,
                    conversions=605,
                    conversion_rate=0.144219,
                    flagsmith_win_probability=0.49,
                    is_control=False,
                ),
            ],
            "metrics": [
                MetricSummary(
                    metric_id="m-search-ctr",
                    name="Search Result Click",
                    event_name="search_result_clicked",
                    metric_type="conversion",
                    total_events=1217,
                    has_data=True,
                    last_event_at=_ago(now, 2),
                ),
                MetricSummary(
                    metric_id="m-search-rev",
                    name="Search Revenue Conversion",
                    event_name="search_revenue_conversion",
                    metric_type="revenue",
                    total_events=0,
                    has_data=False,
                    last_event_at=None,
                ),
            ],
            "feature_config": {
                "feature": {"id": 402, "name": "ai_search_reranker_v2", "type": "MULTIVARIATE"},
                "feature_states": [
                    {
                        "id": 9022,
                        "enabled": True,
                        "updated_at": _ago(now, 72),
                        "multivariate_feature_state_values": [
                            {"id": 1, "name": "control (bm25)", "percentage_allocation": 50.0},
                            {"id": 2, "name": "treatment (neural_v2)", "percentage_allocation": 50.0},
                        ],
                    }
                ],
            },
            "feature_versions": [
                {
                    "uuid": "ver-201",
                    "published": True,
                    "published_at": _ago(now, 72),
                    "change_summary": "Enabled ai_search_reranker_v2 50/50 split",
                }
            ],
            "audit_events": [
                {
                    "id": "aud-8901",
                    "created_date": _ago(now, 72),
                    "author": {"email": "search-team@flagpilot.demo"},
                    "related_object_type": "FEATURE_STATE",
                    "log": "Started ai_search_reranker_v2 multivariate split 50/50",
                }
            ],
        },
        "exp-demo-underpowered": {
            "summary": ExperimentSummary(
                id="exp-demo-underpowered",
                name="Enterprise Onboarding Checklist",
                feature_name="enterprise_onboarding_v1",
                feature_id="feat-403",
                environment_key="demo-prod-env",
                environment_name="Production (Demo Sandbox)",
                status="running",
                source_mode="demo",
                started_at=_ago(now, 14),
                updated_at=_ago(now, 1),
                variant_count=2,
                metric_count=1,
                total_exposures=214,
                has_results=True,
                has_exposures=True,
                missing_data_reasons=[],
                scenario_tag="Insufficient Sample Size (Early Peeking Risk)",
            ),
            "description": "Guided setup checklist for newly provisioned enterprise workspaces.",
            "variants": [
                VariantSummary(
                    variant_id="var-ctrl",
                    name="control",
                    expected_weight_pct=50.0,
                    actual_exposures=108,
                    actual_share_pct=50.47,
                    conversions=6,
                    conversion_rate=0.055556,
                    flagsmith_win_probability=0.24,
                    is_control=True,
                ),
                VariantSummary(
                    variant_id="var-chk",
                    name="treatment (checklist)",
                    expected_weight_pct=50.0,
                    actual_exposures=106,
                    actual_share_pct=49.53,
                    conversions=9,
                    conversion_rate=0.084906,
                    flagsmith_win_probability=0.76,
                    is_control=False,
                ),
            ],
            "metrics": [
                MetricSummary(
                    metric_id="m-activate",
                    name="Workspace Activated (7d)",
                    event_name="workspace_activated",
                    metric_type="conversion",
                    total_events=15,
                    has_data=True,
                    last_event_at=_ago(now, 1),
                ),
            ],
            "feature_config": {
                "feature": {"id": 403, "name": "enterprise_onboarding_v1", "type": "MULTIVARIATE"},
                "feature_states": [
                    {
                        "id": 9033,
                        "enabled": True,
                        "updated_at": _ago(now, 14),
                        "multivariate_feature_state_values": [
                            {"id": 1, "name": "control", "percentage_allocation": 50.0},
                            {"id": 2, "name": "treatment (checklist)", "percentage_allocation": 50.0},
                        ],
                    }
                ],
            },
            "feature_versions": [],
            "audit_events": [],
        },
        "exp-demo-multivariate-stale": {
            "summary": ExperimentSummary(
                id="exp-demo-multivariate-stale",
                name="Pricing Tier Anchoring (4-Arm)",
                feature_name="pricing_tier_anchoring",
                feature_id="feat-404",
                environment_key="demo-prod-env",
                environment_name="Production (Demo Sandbox)",
                status="running",
                source_mode="demo",
                started_at=_ago(now, 480),
                updated_at=_ago(now, 264),
                variant_count=4,
                metric_count=1,
                total_exposures=6400,
                has_results=True,
                has_exposures=True,
                missing_data_reasons=["No metric events recorded in the last 11 days"],
                scenario_tag="Multi-Variant Caution + Stale Data",
            ),
            "description": "Four-arm test of annual discount framing on pricing page.",
            "variants": [
                VariantSummary(
                    variant_id="var-0",
                    name="control",
                    expected_weight_pct=25.0,
                    actual_exposures=1610,
                    actual_share_pct=25.16,
                    conversions=121,
                    conversion_rate=0.075155,
                    flagsmith_win_probability=0.12,
                    is_control=True,
                ),
                VariantSummary(
                    variant_id="var-1",
                    name="anchor_pro_badge",
                    expected_weight_pct=25.0,
                    actual_exposures=1595,
                    actual_share_pct=24.92,
                    conversions=139,
                    conversion_rate=0.087147,
                    flagsmith_win_probability=0.46,
                    is_control=False,
                ),
                VariantSummary(
                    variant_id="var-2",
                    name="annual_savings_pill",
                    expected_weight_pct=25.0,
                    actual_exposures=1602,
                    actual_share_pct=25.03,
                    conversions=145,
                    conversion_rate=0.090512,
                    flagsmith_win_probability=0.35,
                    is_control=False,
                ),
                VariantSummary(
                    variant_id="var-3",
                    name="enterprise_cta_top",
                    expected_weight_pct=25.0,
                    actual_exposures=1593,
                    actual_share_pct=24.89,
                    conversions=118,
                    conversion_rate=0.074074,
                    flagsmith_win_probability=0.07,
                    is_control=False,
                ),
            ],
            "metrics": [
                MetricSummary(
                    metric_id="m-upgrade",
                    name="Plan Upgrade Started",
                    event_name="plan_upgrade_started",
                    metric_type="conversion",
                    total_events=523,
                    has_data=True,
                    last_event_at=_ago(now, 264),
                ),
            ],
            "feature_config": {
                "feature": {"id": 404, "name": "pricing_tier_anchoring", "type": "MULTIVARIATE"},
                "feature_states": [
                    {
                        "id": 9044,
                        "enabled": True,
                        "updated_at": _ago(now, 480),
                        "multivariate_feature_state_values": [
                            {"id": 1, "name": "control", "percentage_allocation": 25.0},
                            {"id": 2, "name": "anchor_pro_badge", "percentage_allocation": 25.0},
                            {"id": 3, "name": "annual_savings_pill", "percentage_allocation": 25.0},
                            {"id": 4, "name": "enterprise_cta_top", "percentage_allocation": 25.0},
                        ],
                    }
                ],
            },
            "feature_versions": [],
            "audit_events": [],
        },
        "exp-demo-healthy-winner": {
            "summary": ExperimentSummary(
                id="exp-demo-healthy-winner",
                name="Edge-Cached Hero Banner",
                feature_name="edge_cached_hero_banner",
                feature_id="feat-405",
                environment_key="demo-prod-env",
                environment_name="Production (Demo Sandbox)",
                status="running",
                source_mode="demo",
                started_at=_ago(now, 168),
                updated_at=_ago(now, 1),
                variant_count=2,
                metric_count=2,
                total_exposures=24800,
                has_results=True,
                has_exposures=True,
                missing_data_reasons=[],
                scenario_tag="Healthy & Statistically Reliable",
            ),
            "description": "Serves pre-rendered hero asset from edge CDN to reduce LCP.",
            "variants": [
                VariantSummary(
                    variant_id="var-ctrl",
                    name="control (origin_hero)",
                    expected_weight_pct=50.0,
                    actual_exposures=12376,
                    actual_share_pct=49.90,
                    conversions=1386,
                    conversion_rate=0.111991,
                    flagsmith_win_probability=0.002,
                    is_control=True,
                ),
                VariantSummary(
                    variant_id="var-edge",
                    name="treatment (edge_hero)",
                    expected_weight_pct=50.0,
                    actual_exposures=12424,
                    actual_share_pct=50.10,
                    conversions=1714,
                    conversion_rate=0.137959,
                    flagsmith_win_probability=0.998,
                    is_control=False,
                ),
            ],
            "metrics": [
                MetricSummary(
                    metric_id="m-signup",
                    name="Free Trial Signup",
                    event_name="trial_signup_submitted",
                    metric_type="conversion",
                    total_events=3100,
                    has_data=True,
                    last_event_at=_ago(now, 1),
                ),
                MetricSummary(
                    metric_id="m-bounce",
                    name="Bounce Rate Guardrail",
                    event_name="session_bounced",
                    metric_type="guardrail",
                    total_events=4910,
                    has_data=True,
                    last_event_at=_ago(now, 1),
                ),
            ],
            "feature_config": {
                "feature": {"id": 405, "name": "edge_cached_hero_banner", "type": "MULTIVARIATE"},
                "feature_states": [
                    {
                        "id": 9055,
                        "enabled": True,
                        "updated_at": _ago(now, 168),
                        "multivariate_feature_state_values": [
                            {"id": 1, "name": "control (origin_hero)", "percentage_allocation": 50.0},
                            {"id": 2, "name": "treatment (edge_hero)", "percentage_allocation": 50.0},
                        ],
                    }
                ],
            },
            "feature_versions": [
                {
                    "uuid": "ver-501",
                    "published": True,
                    "published_at": _ago(now, 168),
                    "change_summary": "Launched 50/50 multivariate test with no subsequent overrides",
                }
            ],
            "audit_events": [
                {
                    "id": "aud-9100",
                    "created_date": _ago(now, 168),
                    "author": {"email": "growth@flagpilot.demo"},
                    "related_object_type": "FEATURE_STATE",
                    "log": "Started Edge-Cached Hero Banner experiment with 50/50 split on edge_cached_hero_banner",
                }
            ],
        },
    }


def list_demo_experiments() -> list[ExperimentSummary]:
    return [entry["summary"] for entry in _demo_catalog().values()]


def get_demo_experiment_bundle(experiment_id: str) -> FlagsmithBundle:
    catalog = _demo_catalog()
    entry = catalog.get(experiment_id)
    if not entry:
        raise FlagsmithConnectorError(
            "not_found",
            f"Demo experiment '{experiment_id}' not found.",
            status_code=404,
        )
    summary: ExperimentSummary = entry["summary"]

    retrieved_sources = [
        "simulated_fixture:experiment_metadata",
        "simulated_fixture:experiment_results",
        "simulated_fixture:experiment_exposures",
        "simulated_fixture:feature_config",
    ]
    unavailable_sources: list[str] = []
    if entry["feature_versions"]:
        retrieved_sources.append("simulated_fixture:feature_versions")
    else:
        unavailable_sources.append("simulated_fixture:feature_versions (none in scenario)")
    if entry["audit_events"]:
        retrieved_sources.append("simulated_fixture:audit_logs")
    else:
        unavailable_sources.append("simulated_fixture:audit_logs (none in scenario)")

    detail = ExperimentDetail(
        **summary.model_dump(),
        description=entry["description"],
        variants=entry["variants"],
        metrics=entry["metrics"],
        feature_config=entry["feature_config"],
        feature_versions=entry["feature_versions"],
        audit_events=entry["audit_events"],
        raw_metadata={
            "demo_notice": "Simulated Flagsmith payload for offline evaluation.",
            "suspicious_exposure_spike": entry.get("suspicious_exposure_spike"),
        },
        retrieved_sources=retrieved_sources,
        unavailable_sources=unavailable_sources,
    )
    return FlagsmithBundle(
        experiment_detail=detail,
        raw_experiment={"id": summary.id, "name": summary.name, "status": summary.status, "source": "simulated_demo_fixture"},
        raw_results={"variants": [v.model_dump() for v in entry["variants"]]},
        raw_exposures={"variants": [{"variant_id": v.variant_id, "exposures": v.actual_exposures} for v in entry["variants"]]},
        raw_feature=entry["feature_config"].get("feature"),
        raw_feature_states=entry["feature_config"].get("feature_states", []),
        raw_versions=entry["feature_versions"],
        raw_audit_logs=entry["audit_events"],
        endpoints_queried=[],  # No live Flagsmith API endpoints queried in demo mode
        retrieved_sources=retrieved_sources,
        unavailable_sources=unavailable_sources,
    )
