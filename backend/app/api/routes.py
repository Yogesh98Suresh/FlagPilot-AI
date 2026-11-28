"""FastAPI route definitions for FlagPilot AI."""

from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.connectors.flagsmith import FlagsmithConnector, FlagsmithConnectorError
from app.core.config import Settings, get_settings
from app.core.auth import TenantContext, VerifiedPrincipal, get_tenant_context, require_roles
from app.core.database import get_db
from app.core.tenancy import get_organization_scoped, scope_statement
from app.engine.gemini_models import discover_gemini_models, normalize_model_name, select_candidate_models
from app.models.db_models import LOCAL_ORGANIZATION_ID, ApprovalRecord, AuditLogRecord, InvestigationRecord
from app.schemas.api_schemas import (
    ApprovalDecisionRequest,
    ApprovalDecisionResponse,
    AuditLogItem,
    ConnectionTestRequest,
    ConnectionTestResponse,
    ExperimentDetail,
    ExperimentsListResponse,
    FeatureProposalAnalyticsResponse,
    FeatureProposalCreateRequest,
    FeatureProposalDecisionRequest,
    FeatureProposalResponse,
    FeatureProposalsListResponse,
    FeaturesListResponse,
    HistoryItem,
    InvestigationCreateRequest,
    InvestigationResponse,
    OverviewResponse,
)
from app.services.approval_service import process_approval_decision
from app.services.feature_proposal_service import (
    create_feature_proposal,
    decide_feature_proposal,
    get_feature_proposal,
    get_feature_proposal_analytics,
    list_feature_proposals,
)
from app.services.investigation_service import (
    get_experiment_detail_for_mode,
    list_experiments_for_mode,
    list_features_for_mode,
    run_investigation,
)

router = APIRouter(prefix="/api", tags=["FlagPilot AI"], dependencies=[Depends(get_tenant_context)])

_LAST_MODEL_REFRESH_TS: float = 0.0
_MODEL_REFRESH_COOLDOWN_SECONDS: float = 10.0


def _ensure_org_flagsmith(context: TenantContext) -> None:
    # Integrations remain globally configured in this milestone. Do not expose
    # one organization's external catalogue or proposal controls to another.
    if context.organization.id != LOCAL_ORGANIZATION_ID:
        raise HTTPException(status_code=503, detail={"code": "organization_integration_unavailable", "message": "Flagsmith credentials are not configured per organization yet."})


def _handle_connector_error(exc: FlagsmithConnectorError) -> HTTPException:
    status_map = {
        "not_found": 404,
        "auth_failed": 401,
        "permission_denied": 403,
        "rate_limited": 429,
        "conflict": 409,
        "baseline_drift": 409,
        "duplicate_proposal": 409,
        "unconfigured": 503,
        "missing_environment": 400,
        "invalid_input": 400,
        "validation_error": 422,
        "demo_disabled": 400,
        "unsupported_action": 400,
    }
    return HTTPException(
        status_code=exc.status_code or status_map.get(exc.code, 502),
        detail={"code": exc.code, "message": exc.message},
    )


@router.get("/settings")
def get_public_settings(settings: Settings = Depends(get_settings)) -> dict:
    return settings.public_settings_status()


@router.get("/ai/models")
async def get_ai_models(
    refresh: bool = Query(default=False),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Return safe, non-secret discovered compatible Gemini models (cache-protected)."""
    global _LAST_MODEL_REFRESH_TS
    if settings.ai_provider != "gemini":
        return {
            "provider": settings.ai_provider,
            "configured_primary_model": settings.ai_model,
            "auto_fallback_enabled": settings.ai_auto_fallback,
            "credentials_configured": settings.has_ai_credentials,
            "from_cache": False,
            "cache_expires_in_seconds": 0,
            "models": [],
            "error_category": None,
            "error_message": f"Model catalogue discovery applies to Gemini provider (current: {settings.ai_provider}).",
        }

    now = time.monotonic()
    effective_refresh = False
    if refresh and (now - _LAST_MODEL_REFRESH_TS) >= _MODEL_REFRESH_COOLDOWN_SECONDS:
        _LAST_MODEL_REFRESH_TS = now
        effective_refresh = True

    catalogue = await discover_gemini_models(settings, force_refresh=effective_refresh)
    ordered = (
        select_candidate_models(
            catalogue.models,
            primary_model=normalize_model_name(settings.ai_model),
            allow_fallback=settings.ai_auto_fallback,
            max_candidates=12,
        )
        if catalogue.models
        else []
    )
    return {
        "provider": "gemini",
        "configured_primary_model": normalize_model_name(settings.ai_model),
        "auto_fallback_enabled": settings.ai_auto_fallback,
        "credentials_configured": settings.has_ai_credentials,
        "from_cache": catalogue.from_cache,
        "cache_expires_in_seconds": catalogue.cache_expires_in_seconds,
        "models": [
            {
                "name": m.name,
                "display_name": m.display_name,
                "tier": m.tier,
                "is_stable": m.is_stable,
            }
            for m in ordered
        ],
        "error_category": catalogue.error_category,
        "error_message": catalogue.error_message,
    }


@router.post("/connection/test", response_model=ConnectionTestResponse)
async def test_connection(
    payload: ConnectionTestRequest | None = None,
    settings: Settings = Depends(get_settings),
    context: TenantContext = Depends(get_tenant_context),
) -> ConnectionTestResponse:
    _ensure_org_flagsmith(context)
    req = payload or ConnectionTestRequest()
    if req.mode == "demo":
        if not settings.demo_mode_enabled:
            raise HTTPException(status_code=400, detail={"code": "demo_disabled", "message": "Demo mode is disabled."})
        return ConnectionTestResponse(
            connected=True,
            mode="demo",
            status="demo_ready",
            message="Demo Sandbox active with 5 simulated Flagsmith experiment scenarios.",
            organisations_count=1,
            projects_count=1,
            environments_checked=["Production (Demo Sandbox)"],
            details={"simulated": True},
        )

    if req.mode == "auto" and not settings.has_flagsmith_token:
        if settings.demo_mode_enabled:
            return ConnectionTestResponse(
                connected=True,
                mode="demo",
                status="demo_ready",
                message="No live FLAGSMITH_API_TOKEN configured; Demo Sandbox ready.",
                organisations_count=1,
                projects_count=1,
                environments_checked=["Production (Demo Sandbox)"],
                details={"simulated": True},
            )
        return ConnectionTestResponse(
            connected=False,
            mode="unconfigured",
            status="unconfigured",
            message="FLAGSMITH_API_TOKEN is not configured and demo mode is disabled.",
        )

    connector = FlagsmithConnector(settings)
    return await connector.test_connection(
        environment_api_key=req.environment_api_key,
        project_id=req.project_id,
    )


@router.get("/experiments", response_model=ExperimentsListResponse)
async def list_experiments(
    mode: Literal["auto", "live", "demo"] = Query(default="auto"),
    environment_key: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
    context: TenantContext = Depends(get_tenant_context),
) -> ExperimentsListResponse:
    _ensure_org_flagsmith(context)
    try:
        return await list_experiments_for_mode(
            requested_mode=mode,
            environment_key=environment_key,
            settings=settings,
        )
    except FlagsmithConnectorError as exc:
        raise _handle_connector_error(exc) from exc


@router.get("/features", response_model=FeaturesListResponse)
async def list_features(
    mode: Literal["auto", "live", "demo"] = Query(default="auto"),
    environment_key: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
    context: TenantContext = Depends(get_tenant_context),
) -> FeaturesListResponse:
    _ensure_org_flagsmith(context)
    try:
        return await list_features_for_mode(
            requested_mode=mode,
            environment_key=environment_key,
            settings=settings,
        )
    except FlagsmithConnectorError as exc:
        raise _handle_connector_error(exc) from exc


@router.post("/feature-proposals", response_model=FeatureProposalResponse, status_code=201)
async def create_feature_change_proposal(
    payload: FeatureProposalCreateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    context: TenantContext = Depends(get_tenant_context),
) -> FeatureProposalResponse:
    _ensure_org_flagsmith(context)
    try:
        return await create_feature_proposal(req=payload, db=db, settings=settings, requester_subject=context.user.auth0_sub)
    except FlagsmithConnectorError as exc:
        raise _handle_connector_error(exc) from exc


@router.get("/feature-proposals", response_model=FeatureProposalsListResponse)
def list_feature_change_proposals(
    status: Literal["pending", "approved", "rejected", "executed", "failed"] | None = Query(default=None),
    feature_id: str | None = Query(default=None),
    environment_key: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    context: TenantContext = Depends(get_tenant_context),
) -> FeatureProposalsListResponse:
    return list_feature_proposals(
        db=db,
        status=status,
        feature_id=feature_id,
        environment_key=environment_key,
        limit=limit,
        offset=offset,
        requested_by=context.user.auth0_sub if isinstance(context, TenantContext) and context.membership.role == "member" else None,
    )


@router.get("/feature-proposals/analytics", response_model=FeatureProposalAnalyticsResponse)
def get_feature_change_proposal_analytics(
    db: Session = Depends(get_db),
    context: TenantContext = Depends(get_tenant_context),
) -> FeatureProposalAnalyticsResponse:
    return get_feature_proposal_analytics(db=db, requested_by=context.user.auth0_sub if isinstance(context, TenantContext) and context.membership.role == "member" else None)


@router.get("/feature-proposals/{proposal_id}", response_model=FeatureProposalResponse)
def get_feature_change_proposal(
    proposal_id: str,
    db: Session = Depends(get_db),
    context: TenantContext = Depends(get_tenant_context),
) -> FeatureProposalResponse:
    try:
        proposal = get_feature_proposal(db=db, proposal_id=proposal_id)
        if isinstance(context, TenantContext) and context.membership.role == "member" and proposal.requested_by != context.user.auth0_sub:
            raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Proposal not found."})
        return proposal
    except FlagsmithConnectorError as exc:
        raise _handle_connector_error(exc) from exc


@router.post("/feature-proposals/{proposal_id}/decide", response_model=FeatureProposalResponse)
async def decide_feature_change_proposal(
    proposal_id: str,
    payload: FeatureProposalDecisionRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    context: TenantContext = Depends(require_roles("owner", "admin")),
) -> FeatureProposalResponse:
    _ensure_org_flagsmith(context)
    try:
        return await decide_feature_proposal(
            proposal_id=proposal_id,
            req=payload.model_copy(update={"decided_by": context.user.auth0_sub}),
            db=db,
            settings=settings,
            actor_subject=context.user.auth0_sub,
        )
    except FlagsmithConnectorError as exc:
        raise _handle_connector_error(exc) from exc


@router.get("/experiments/{experiment_id}", response_model=ExperimentDetail)
async def get_experiment(
    experiment_id: str,
    mode: Literal["auto", "live", "demo"] = Query(default="auto"),
    environment_key: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
    context: TenantContext = Depends(get_tenant_context),
) -> ExperimentDetail:
    _ensure_org_flagsmith(context)
    try:
        return await get_experiment_detail_for_mode(
            experiment_id=experiment_id,
            requested_mode=mode,
            environment_key=environment_key,
            settings=settings,
        )
    except FlagsmithConnectorError as exc:
        raise _handle_connector_error(exc) from exc


@router.post("/investigations", response_model=InvestigationResponse, status_code=201)
async def create_investigation(
    payload: InvestigationCreateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    context: TenantContext = Depends(get_tenant_context),
) -> InvestigationResponse:
    _ensure_org_flagsmith(context)
    try:
        return await run_investigation(req=payload, db=db, settings=settings, requested_by=context.user.auth0_sub)
    except FlagsmithConnectorError as exc:
        raise _handle_connector_error(exc) from exc


@router.get("/investigations/{investigation_id}", response_model=InvestigationResponse)
def get_investigation(investigation_id: str, db: Session = Depends(get_db), context: TenantContext = Depends(get_tenant_context)) -> InvestigationResponse:
    record = get_organization_scoped(db, InvestigationRecord, investigation_id)
    if not record:
        raise HTTPException(
            status_code=404,
            detail={"code": "not_found", "message": f"Investigation '{investigation_id}' not found."},
        )
    if isinstance(context, TenantContext) and context.membership.role == "member" and record.requested_by != context.user.auth0_sub:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "Investigation not found."})
    return InvestigationResponse.model_validate(record.payload_json)


@router.post("/investigations/{investigation_id}/approve", response_model=ApprovalDecisionResponse)
async def approve_investigation_action(
    investigation_id: str,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    context: TenantContext = Depends(require_roles("owner", "admin")),
) -> ApprovalDecisionResponse:
    try:
        return await process_approval_decision(
            investigation_id=investigation_id,
            req=payload.model_copy(update={"decided_by": context.user.auth0_sub}),
            db=db,
            settings=settings,
            actor_subject=context.user.auth0_sub,
        )
    except FlagsmithConnectorError as exc:
        raise _handle_connector_error(exc) from exc


@router.get("/history", response_model=list[HistoryItem])
def get_history(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    context: TenantContext = Depends(get_tenant_context),
) -> list[HistoryItem]:
    filters = [InvestigationRecord.requested_by == context.user.auth0_sub] if isinstance(context, TenantContext) and context.membership.role == "member" else []
    rows = db.scalars(
        scope_statement(
            select(InvestigationRecord)
            .where(*filters)
            .order_by(desc(InvestigationRecord.created_at))
            .limit(limit),
            InvestigationRecord,
        )
    ).all()

    pending_counts = dict(
        db.execute(
            scope_statement(
                select(ApprovalRecord.investigation_id, func.count(ApprovalRecord.id))
                .where(ApprovalRecord.status == "pending")
                .group_by(ApprovalRecord.investigation_id),
                ApprovalRecord,
            )
        ).all()
    )

    return [
        HistoryItem(
            id=row.id,
            experiment_id=row.experiment_id,
            experiment_name=row.experiment_name,
            environment_key=row.environment_key,
            source_mode=row.source_mode,  # type: ignore[arg-type]
            trust_verdict=row.trust_verdict,  # type: ignore[arg-type]
            risk_level=row.risk_level,  # type: ignore[arg-type]
            evidence_completeness_score=row.confidence_score,
            findings_count=row.findings_count,
            pending_approvals=int(pending_counts.get(row.id, 0)),
            created_at=row.created_at.isoformat(),
        )
        for row in rows
    ]


@router.get("/overview", response_model=OverviewResponse)
async def get_overview(
    mode: Literal["auto", "live", "demo"] = Query(default="auto"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    context: TenantContext = Depends(get_tenant_context),
) -> OverviewResponse:
    _ensure_org_flagsmith(context)
    conn = await test_connection(ConnectionTestRequest(mode=mode), settings=settings, context=context)
    experiments_count = 0
    if conn.connected:
        try:
            exp_list = await list_experiments_for_mode(
                requested_mode=mode,
                environment_key=None,
                settings=settings,
            )
            experiments_count = len(exp_list.experiments)
        except FlagsmithConnectorError:
            experiments_count = 0

    all_invs = db.scalars(
        scope_statement(
            select(InvestigationRecord)
            .where(InvestigationRecord.requested_by == context.user.auth0_sub if context.membership.role == "member" else True)
            .order_by(desc(InvestigationRecord.created_at)),
            InvestigationRecord,
        )
    ).all()

    trust_dist: dict[str, int] = {}
    risk_dist: dict[str, int] = {}
    top_findings: list[dict] = []
    for inv in all_invs:
        trust_dist[inv.trust_verdict] = trust_dist.get(inv.trust_verdict, 0) + 1
        risk_dist[inv.risk_level] = risk_dist.get(inv.risk_level, 0) + 1
        if len(top_findings) < 6:
            payload = inv.payload_json or {}
            for f in payload.get("findings") or []:
                if f.get("severity") in {"critical", "high", "medium"}:
                    top_findings.append(
                        {
                            "investigation_id": inv.id,
                            "experiment_name": inv.experiment_name,
                            "finding_type": f.get("finding_type"),
                            "severity": f.get("severity"),
                            "title": f.get("title"),
                            "epistemic_status": f.get("epistemic_status"),
                        }
                    )
                    if len(top_findings) >= 6:
                        break

    recent_history = get_history(limit=6, db=db, context=context)
    member_inv_filter = (
        ApprovalRecord.investigation_id.in_([inv.id for inv in all_invs])
        if all_invs
        else False
    ) if context.membership.role == "member" else True
    pending_approvals_count = db.scalar(
        scope_statement(
            select(func.count(ApprovalRecord.id)).where(
                ApprovalRecord.status == "pending",
                member_inv_filter,
            ),
            ApprovalRecord,
        )
    ) or 0
    audit_events_count = db.scalar(
        scope_statement(select(func.count(AuditLogRecord.id)).where(AuditLogRecord.actor_subject == context.user.auth0_sub if context.membership.role == "member" else True), AuditLogRecord)
    ) or 0

    return OverviewResponse(
        connection_status=conn,
        experiments_count=experiments_count,
        investigations_count=len(all_invs),
        trust_distribution=trust_dist,
        risk_distribution=risk_dist,
        recent_investigations=recent_history,
        top_findings=top_findings,
        pending_approvals_count=int(pending_approvals_count),
        audit_events_count=int(audit_events_count),
    )


@router.get("/audit-logs", response_model=list[AuditLogItem])
def get_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    target_type: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    db: Session = Depends(get_db),
    context: TenantContext = Depends(require_roles("owner", "admin")),
) -> list[AuditLogItem]:
    filters = []
    if target_type:
        filters.append(AuditLogRecord.target_type == target_type.strip())
    if event_type:
        filters.append(AuditLogRecord.event_type == event_type.strip())

    rows = db.scalars(
        scope_statement(
            select(AuditLogRecord)
            .where(*filters)
            .order_by(desc(AuditLogRecord.created_at), desc(AuditLogRecord.id))
            .limit(limit),
            AuditLogRecord,
        )
    ).all()
    return [
        AuditLogItem(
            id=r.id,
            event_type=r.event_type,
            actor=r.actor,
            target_type=r.target_type,
            target_id=r.target_id,
            details_json=r.details_json,
            created_at=r.created_at.isoformat(),
        )
        for r in rows
    ]
