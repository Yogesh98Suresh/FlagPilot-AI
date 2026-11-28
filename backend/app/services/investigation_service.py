"""Investigation orchestration service: retrieval -> deterministic analysis -> AI explanation -> SQLite."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.connectors.demo_fixtures import get_demo_experiment_bundle, list_demo_experiments
from app.connectors.flagsmith import FlagsmithBundle, FlagsmithConnector, FlagsmithConnectorError
from app.core.config import Settings
from app.core.tenancy import organization_for_new_record
from app.engine.ai_agent import generate_ai_explanation
from app.engine.analyzer import analyze_experiment_bundle
from app.models.db_models import ApprovalRecord, AuditLogRecord, InvestigationRecord
from app.schemas.api_schemas import (
    ExperimentDetail,
    ExperimentsListResponse,
    FeaturesListResponse,
    InvestigationCreateRequest,
    InvestigationResponse,
    InvestigationStep,
    RecommendedAction,
)


def resolve_effective_mode(requested_mode: str, settings: Settings) -> str:
    if requested_mode == "live":
        return "live"
    if requested_mode == "demo":
        if not settings.demo_mode_enabled:
            raise FlagsmithConnectorError("demo_disabled", "Demo mode is disabled by server configuration.", 400)
        return "demo"
    # auto mode
    if settings.has_flagsmith_token:
        return "live"
    if settings.demo_mode_enabled:
        return "demo"
    return "unconfigured"


async def list_experiments_for_mode(
    requested_mode: str,
    environment_key: str | None,
    settings: Settings,
    connector: FlagsmithConnector | None = None,
) -> ExperimentsListResponse:
    effective = resolve_effective_mode(requested_mode, settings)
    if effective == "unconfigured":
        return ExperimentsListResponse(
            mode="unconfigured",
            experiments=[],
            warnings=["FLAGSMITH_API_TOKEN is not configured and DEMO_MODE_ENABLED is false."],
        )
    if effective == "demo":
        return ExperimentsListResponse(
            mode="demo",
            experiments=list_demo_experiments(),
            warnings=["Showing clearly-labeled simulated Flagsmith demo experiments (no live token active)."],
        )
    client = connector or FlagsmithConnector(settings)
    experiments, warnings = await client.list_experiments(environment_key=environment_key)
    return ExperimentsListResponse(mode="live", experiments=experiments, warnings=warnings)


async def list_features_for_mode(
    requested_mode: str,
    environment_key: str | None,
    settings: Settings,
    connector: FlagsmithConnector | None = None,
) -> FeaturesListResponse:
    effective = resolve_effective_mode(requested_mode, settings)

    if effective == "unconfigured":
        return FeaturesListResponse(
            mode="unconfigured",
            features=[],
            warnings=[
                "FLAGSMITH_API_TOKEN is not configured and DEMO_MODE_ENABLED is false."
            ],
        )

    if effective == "demo":
        return FeaturesListResponse(
            mode="demo",
            features=[],
            warnings=[
                "The feature catalogue is live-only; demo mode does not simulate project feature flags."
            ],
        )

    client = connector or FlagsmithConnector(settings)
    features, warnings = await client.list_features(
        environment_key=environment_key
    )
    return FeaturesListResponse(
        mode="live",
        features=features,
        warnings=warnings,
    )

async def get_experiment_detail_for_mode(
    experiment_id: str,
    requested_mode: str,
    environment_key: str | None,
    settings: Settings,
    connector: FlagsmithConnector | None = None,
) -> ExperimentDetail:
    effective = resolve_effective_mode(requested_mode, settings)
    if effective == "unconfigured":
        raise FlagsmithConnectorError(
            "unconfigured",
            "Flagsmith is not configured and demo mode is disabled.",
            status_code=503,
        )
    if effective == "demo":
        return get_demo_experiment_bundle(experiment_id).experiment_detail
    client = connector or FlagsmithConnector(settings)
    bundle = await client.get_experiment_bundle(experiment_id=experiment_id, environment_key=environment_key)
    return bundle.experiment_detail


async def run_investigation(
    req: InvestigationCreateRequest,
    db: Session,
    settings: Settings,
    connector: FlagsmithConnector | None = None,
    requested_by: str | None = None,
) -> InvestigationResponse:
    """Execute end-to-end experiment investigation and persist results + approval proposals."""
    effective = resolve_effective_mode(req.mode, settings)
    if effective == "unconfigured":
        raise FlagsmithConnectorError(
            "unconfigured",
            "Cannot investigate: FLAGSMITH_API_TOKEN is not configured and demo mode is disabled.",
            status_code=503,
        )

    bundle: FlagsmithBundle
    if effective == "demo":
        bundle = get_demo_experiment_bundle(req.experiment_id)
    else:
        client = connector or FlagsmithConnector(settings)
        bundle = await client.get_experiment_bundle(
            experiment_id=req.experiment_id,
            environment_key=req.environment_key,
        )

    detail = bundle.experiment_detail
    analysis = analyze_experiment_bundle(bundle)

    ai_explanation = await generate_ai_explanation(
        detail=detail,
        analysis=analysis,
        settings=settings,
        include_ai=req.include_ai_explanation,
    )

    steps = list(analysis.steps)
    steps.append(
        InvestigationStep(
            step_key="ai_synthesis",
            label="Synthesize grounded explanation & uncertainty report",
            status="completed" if ai_explanation.status == "generated" else "warning",
            detail=(
                f"Generated via {ai_explanation.provider}/{ai_explanation.actual_model or ai_explanation.model}"
                + (
                    f" (fallback from {ai_explanation.requested_model} after {ai_explanation.attempts_count} attempt(s))."
                    if ai_explanation.fallback_used and ai_explanation.requested_model
                    else "."
                )
                if ai_explanation.status == "generated"
                else f"Used deterministic narrative ({ai_explanation.status})."
            ),
            duration_ms=35,
        )
    )

    investigation_id = f"inv-{uuid.uuid4().hex[:12]}"
    created_at = datetime.now(timezone.utc).isoformat()

    # Persist ApprovalRecords for recommendations
    persisted_recommendations: list[RecommendedAction] = []
    for rec in analysis.recommendations:
        approval_id = f"apr-{uuid.uuid4().hex[:10]}"
        initial_status = "pending" if rec.supported_for_execution else "proposal_only"
        db.add(
            ApprovalRecord(
                id=approval_id,
                organization_id=organization_for_new_record(),
                investigation_id=investigation_id,
                action_type=rec.action_type,
                title=rec.title,
                target_id=detail.id,
                environment_key=detail.environment_key,
                source_mode=detail.source_mode,
                reasoning=rec.reasoning,
                expected_impact=rec.expected_impact,
                supported_for_execution=rec.supported_for_execution,
                status=initial_status,
            )
        )
        persisted_recommendations.append(
            rec.model_copy(update={"approval_id": approval_id, "approval_status": initial_status})
        )

    response = InvestigationResponse(
        id=investigation_id,
        experiment_id=detail.id,
        experiment_name=detail.name,
        feature_name=detail.feature_name,
        environment_key=detail.environment_key,
        source_mode=detail.source_mode,
        status="completed",
        trust_verdict=analysis.trust_verdict,
        risk_level=analysis.risk_level,
        evidence_completeness_score=analysis.evidence_completeness_score,
        headline=analysis.headline,
        created_at=created_at,
        retrieved_sources=analysis.retrieved_sources,
        unavailable_sources=analysis.unavailable_sources,
        steps=steps,
        variants=analysis.variants,
        metrics=detail.metrics,
        findings=analysis.findings,
        evidence_catalog=analysis.evidence_catalog,
        config_correlations=analysis.config_correlations,
        unknowns_and_gaps=analysis.unknowns_and_gaps,
        recommendations=persisted_recommendations,
        ai_explanation=ai_explanation,
        statistical_summary=analysis.statistical_summary,
    )

    db.add(
        InvestigationRecord(
            id=investigation_id,
            organization_id=organization_for_new_record(),
            requested_by=requested_by,
            experiment_id=detail.id,
            experiment_name=detail.name,
            environment_key=detail.environment_key,
            source_mode=detail.source_mode,
            trust_verdict=analysis.trust_verdict,
            risk_level=analysis.risk_level,
            confidence_score=analysis.evidence_completeness_score,
            findings_count=len(analysis.findings),
            payload_json=response.model_dump(),
        )
    )
    db.add(
        AuditLogRecord(
            id=f"log-{uuid.uuid4().hex[:10]}",
            organization_id=organization_for_new_record(),
            event_type="INVESTIGATION_COMPLETED",
            actor=requested_by or "flagpilot-agent",
            actor_subject=requested_by,
            target_type="experiment",
            target_id=detail.id,
            details_json={
                "investigation_id": investigation_id,
                "source_mode": detail.source_mode,
                "trust_verdict": analysis.trust_verdict,
                "risk_level": analysis.risk_level,
                "findings_count": len(analysis.findings),
            },
        )
    )
    db.commit()
    return response
