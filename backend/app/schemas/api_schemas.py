"""Pydantic v2 API schemas for FlagPilot AI."""

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

TrustVerdict = Literal["TRUSTWORTHY", "CAUTION", "UNRELIABLE", "INSUFFICIENT_DATA", "UNKNOWN"]
RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL", "UNKNOWN"]
FindingSeverity = Literal["info", "low", "medium", "high", "critical"]
EpistemicStatus = Literal[
    "CONFIRMED_FACT",
    "HEURISTIC",
    "POSSIBLE_EXPLANATION",
    "INSUFFICIENT_DATA",
]
SignalStrength = Literal["STRONG", "MODERATE", "LIMITED"]
SourceMode = Literal["live", "demo"]
ApprovalStatus = Literal[
    "pending",
    "approved",
    "rejected",
    "executed",
    "failed",
    "proposal_only",
]
FeatureProposalStatus = Literal["pending", "approved", "rejected", "executed", "failed"]
FeatureProposalValidationStatus = Literal["valid", "warning", "invalid"]


class EvidenceItem(BaseModel):
    id: str
    source: str
    source_kind: Literal["simulated_fixture", "live_flagsmith_api", "local_computation"] = "local_computation"
    endpoint_or_origin: str
    timestamp: str | None = None
    summary: str
    raw_excerpt: dict[str, Any] | list[Any] | str | None = None


class Finding(BaseModel):
    id: str
    finding_type: str
    severity: FindingSeverity
    title: str
    description: str
    epistemic_status: EpistemicStatus
    signal_strength: SignalStrength = "STRONG"
    signal_basis: str = "Deterministic check"
    timestamp: str | None = None
    evidence_source: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    metrics_involved: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_confidence(cls, data: Any) -> Any:
        if isinstance(data, dict) and "signal_strength" not in data and "confidence" in data:
            val = float(data.get("confidence") or 0.0)
            data = {
                **data,
                "signal_strength": "STRONG" if val >= 0.9 else "MODERATE" if val >= 0.7 else "LIMITED",
            }
        return data


class InvestigationStep(BaseModel):
    step_key: str
    label: str
    status: Literal["completed", "unavailable", "skipped", "warning"]
    detail: str
    duration_ms: int = 0


class VariantSummary(BaseModel):
    variant_id: str
    name: str
    expected_weight_pct: float | None = None
    actual_exposures: int | None = None
    actual_share_pct: float | None = None
    conversions: int | None = None
    conversion_rate: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    flagsmith_win_probability: float | None = None
    is_control: bool = False


class MetricSummary(BaseModel):
    metric_id: str
    name: str
    event_name: str | None = None
    metric_type: str | None = None
    total_events: int | None = None
    has_data: bool = False
    last_event_at: str | None = None


class ConfigChangeCorrelation(BaseModel):
    event_id: str
    timestamp: str | None = None
    actor: str | None = None
    log_message: str
    related_object_type: str | None = None
    temporal_relation: Literal["before_anomaly", "during_experiment", "after_anomaly", "unknown"]
    correlation_assessment: str
    is_causal_proven: bool = False


class RecommendedAction(BaseModel):
    id: str
    approval_id: str | None = None
    action_type: str
    title: str
    reasoning: str
    expected_impact: str
    risk_note: str
    supported_for_execution: bool = False
    approval_status: ApprovalStatus = "proposal_only"
    execution_result: dict[str, Any] | None = None
    verified_state: dict[str, Any] | None = None


class AIExplanation(BaseModel):
    provider: str
    model: str
    requested_model: str = ""
    actual_model: str = ""
    status: Literal["generated", "fallback_deterministic", "unavailable"]
    fallback_used: bool = False
    attempts_count: int = 0
    error_category: str | None = None
    generated_at: str | None = None
    executive_summary: str
    what_happened: str
    uncertainty_notes: list[str] = Field(default_factory=list)
    implications: list[str] = Field(default_factory=list)
    recommended_next_steps: list[str] = Field(default_factory=list)
    error_detail: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_ai_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            model_val = str(data.get("model") or "")
            if not data.get("requested_model") and model_val:
                data = {**data, "requested_model": model_val}
            if not data.get("actual_model") and model_val:
                data = {**data, "actual_model": model_val}
        return data


class ExperimentSummary(BaseModel):
    id: str
    name: str
    feature_name: str | None = None
    feature_id: str | None = None
    environment_key: str = ""
    environment_name: str = ""
    status: str = "unknown"
    source_mode: SourceMode = "live"
    started_at: str | None = None
    updated_at: str | None = None
    variant_count: int = 0
    metric_count: int = 0
    total_exposures: int | None = None
    has_results: bool = False
    has_exposures: bool = False
    missing_data_reasons: list[str] = Field(default_factory=list)
    scenario_tag: str | None = None


class FeatureSummary(BaseModel):
    id: str
    name: str
    description: str | None = None
    type: str | None = None
    project_id: str | None = None
    environment_key: str = ""
    environment_name: str = ""
    enabled: bool | None = None
    value: Any = None
    feature_state_id: str | None = None
    source_mode: SourceMode = "live"


class FeaturesListResponse(BaseModel):
    mode: Literal["live", "demo", "unconfigured"]
    features: list[FeatureSummary] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class FeatureProposalBaseline(BaseModel):
    feature_id: str
    feature_name: str
    description: str | None = None
    feature_type: str | None = None
    project_id: str
    environment_key: str
    environment_name: str
    enabled: bool | None = None
    value: Any = None
    feature_state_id: str | None = None
    multivariate_options: list[dict[str, Any]] = Field(default_factory=list)
    source_mode: SourceMode = "live"
    captured_at: str
    warnings: list[str] = Field(default_factory=list)


class FeatureProposalCreateRequest(BaseModel):
    feature_id: str = Field(min_length=1, max_length=128)
    environment_key: str = Field(min_length=1, max_length=128)
    change_enabled: bool = False
    proposed_enabled: bool | None = None
    change_value: bool = False
    proposed_value: Any = None
    reason: str = Field(min_length=1, max_length=2000)
    requested_by: str = Field(default="operator", min_length=1, max_length=255)
    mode: Literal["auto", "live"] = "live"
    include_ai_explanation: bool = True


class FeatureProposalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    decision_note: str = Field(default="", max_length=2000)
    decided_by: str = Field(default="operator", min_length=1, max_length=255)


class FeatureProposalValidationResult(BaseModel):
    is_valid: bool
    validation_status: FeatureProposalValidationStatus
    messages: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    risk_level: RiskLevel
    risk_factors: list[str] = Field(default_factory=list)
    has_enabled_change: bool = False
    has_value_change: bool = False
    effective_proposed_enabled: bool | None = None
    effective_proposed_value: Any = None
    serialized_value_bytes: int = 0


class FeatureProposalResponse(BaseModel):
    id: str
    project_id: str
    feature_id: str
    feature_name: str
    feature_type: str | None = None
    environment_key: str
    environment_name: str
    feature_state_id: str | None = None
    source_mode: SourceMode = "live"
    change_enabled: bool = False
    current_enabled: bool | None = None
    proposed_enabled: bool | None = None
    change_value: bool = False
    current_value: Any = None
    proposed_value: Any = None
    validation_status: FeatureProposalValidationStatus
    validation_messages: list[str] = Field(default_factory=list)
    risk_level: RiskLevel
    risk_factors: list[str] = Field(default_factory=list)
    ai_assessment: AIExplanation | dict[str, Any] | None = None
    reason: str
    requested_by: str
    status: FeatureProposalStatus
    decided_by: str | None = None
    decision_note: str | None = None
    decided_at: str | None = None
    execution_blocked_reason: str | None = None
    created_at: str


class FeatureProposalsListResponse(BaseModel):
    proposals: list[FeatureProposalResponse] = Field(default_factory=list)
    total: int = 0


class FeatureProposalAnalyticsResponse(BaseModel):
    total: int = 0
    by_status: dict[FeatureProposalStatus, int] = Field(default_factory=dict)
    by_risk: dict[RiskLevel, int] = Field(default_factory=dict)
    scope: Literal["full_dataset", "paginated_sample", "organization"] = "full_dataset"
    scope_note: str

class ExperimentDetail(ExperimentSummary):
    description: str | None = None
    variants: list[VariantSummary] = Field(default_factory=list)
    metrics: list[MetricSummary] = Field(default_factory=list)
    feature_config: dict[str, Any] = Field(default_factory=dict)
    feature_versions: list[dict[str, Any]] = Field(default_factory=list)
    audit_events: list[dict[str, Any]] = Field(default_factory=list)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)
    retrieved_sources: list[str] = Field(default_factory=list)
    unavailable_sources: list[str] = Field(default_factory=list)


class InvestigationCreateRequest(BaseModel):
    experiment_id: str
    environment_key: str | None = None
    mode: Literal["auto", "live", "demo"] = "auto"
    include_ai_explanation: bool = True


class InvestigationResponse(BaseModel):
    id: str
    experiment_id: str
    experiment_name: str
    feature_name: str | None = None
    environment_key: str
    source_mode: SourceMode
    status: str = "completed"
    trust_verdict: TrustVerdict
    risk_level: RiskLevel
    evidence_completeness_score: float = Field(ge=0.0, le=1.0)
    evidence_completeness_note: str = (
        "Deterministic fraction of expected telemetry and Flagsmith configuration sources retrieved; "
        "not a calibrated probability that the verdict is correct."
    )
    headline: str
    created_at: str
    retrieved_sources: list[str] = Field(default_factory=list)
    unavailable_sources: list[str] = Field(default_factory=list)
    steps: list[InvestigationStep] = Field(default_factory=list)
    variants: list[VariantSummary] = Field(default_factory=list)
    metrics: list[MetricSummary] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    evidence_catalog: list[EvidenceItem] = Field(default_factory=list)
    config_correlations: list[ConfigChangeCorrelation] = Field(default_factory=list)
    unknowns_and_gaps: list[str] = Field(default_factory=list)
    recommendations: list[RecommendedAction] = Field(default_factory=list)
    ai_explanation: AIExplanation
    statistical_summary: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_completeness(cls, data: Any) -> Any:
        if isinstance(data, dict) and "evidence_completeness_score" not in data and "confidence_score" in data:
            data = {**data, "evidence_completeness_score": data["confidence_score"]}
        return data


class HistoryItem(BaseModel):
    id: str
    experiment_id: str
    experiment_name: str
    environment_key: str
    source_mode: SourceMode
    trust_verdict: TrustVerdict
    risk_level: RiskLevel
    evidence_completeness_score: float
    findings_count: int
    pending_approvals: int = 0
    created_at: str


class ApprovalDecisionRequest(BaseModel):
    approval_id: str
    decision: Literal["approve", "reject"]
    decision_note: str = ""
    decided_by: str = Field(default="operator", max_length=255)


class ApprovalDecisionResponse(BaseModel):
    approval_id: str
    investigation_id: str
    action_type: str
    status: ApprovalStatus
    supported_for_execution: bool
    executed: bool
    message: str
    execution_result: dict[str, Any] | None = None
    verified_state: dict[str, Any] | None = None
    decided_at: str


class ConnectionTestRequest(BaseModel):
    mode: Literal["auto", "live", "demo"] = "auto"
    environment_api_key: str | None = None
    project_id: str | None = None


class ConnectionTestResponse(BaseModel):
    connected: bool
    mode: Literal["live", "demo", "unconfigured"]
    status: Literal["connected", "auth_failed", "permission_denied", "rate_limited", "network_error", "unconfigured", "demo_ready"]
    message: str
    organisations_count: int | None = None
    projects_count: int | None = None
    environments_checked: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class ExperimentsListResponse(BaseModel):
    mode: Literal["live", "demo", "unconfigured"]
    experiments: list[ExperimentSummary]
    warnings: list[str] = Field(default_factory=list)


class OverviewResponse(BaseModel):
    connection_status: ConnectionTestResponse
    experiments_count: int
    investigations_count: int
    trust_distribution: dict[str, int]
    risk_distribution: dict[str, int]
    recent_investigations: list[HistoryItem]
    top_findings: list[dict[str, Any]]
    pending_approvals_count: int
    audit_events_count: int


class AuditLogItem(BaseModel):
    id: str
    event_type: str
    actor: str
    target_type: str
    target_id: str
    details_json: dict[str, Any]
    created_at: str

