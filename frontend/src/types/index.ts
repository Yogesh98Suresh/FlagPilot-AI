export type TrustVerdict =
  | "TRUSTWORTHY"
  | "CAUTION"
  | "UNRELIABLE"
  | "INSUFFICIENT_DATA"
  | "UNKNOWN";

export type RiskLevel = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL" | "UNKNOWN";

export type FindingSeverity = "info" | "low" | "medium" | "high" | "critical";

export type EpistemicStatus =
  | "CONFIRMED_FACT"
  | "HEURISTIC"
  | "POSSIBLE_EXPLANATION"
  | "INSUFFICIENT_DATA";

export type SignalStrength = "STRONG" | "MODERATE" | "LIMITED";
export type SourceKind = "simulated_fixture" | "live_flagsmith_api" | "local_computation";
export type SourceMode = "live" | "demo";
export type ModePreference = "auto" | "live" | "demo";

export type ApprovalStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "executed"
  | "failed"
  | "proposal_only";

export type FeatureProposalStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "executed"
  | "failed";

export type FeatureProposalValidationStatus = "valid" | "warning" | "invalid";

export interface EvidenceItem {
  id: string;
  source: string;
  source_kind: SourceKind;
  endpoint_or_origin: string;
  timestamp?: string | null;
  summary: string;
  raw_excerpt?: unknown;
}

export interface Finding {
  id: string;
  finding_type: string;
  severity: FindingSeverity;
  title: string;
  description: string;
  epistemic_status: EpistemicStatus;
  signal_strength: SignalStrength;
  signal_basis: string;
  timestamp?: string | null;
  evidence_source: string;
  evidence: EvidenceItem[];
  metrics_involved: string[];
}

export interface InvestigationStep {
  step_key: string;
  label: string;
  status: "completed" | "unavailable" | "skipped" | "warning";
  detail: string;
  duration_ms: number;
}

export interface VariantSummary {
  variant_id: string;
  name: string;
  expected_weight_pct?: number | null;
  actual_exposures?: number | null;
  actual_share_pct?: number | null;
  conversions?: number | null;
  conversion_rate?: number | null;
  ci_low?: number | null;
  ci_high?: number | null;
  flagsmith_win_probability?: number | null;
  is_control: boolean;
}

export interface MetricSummary {
  metric_id: string;
  name: string;
  event_name?: string | null;
  metric_type?: string | null;
  total_events?: number | null;
  has_data: boolean;
  last_event_at?: string | null;
}

export interface ConfigChangeCorrelation {
  event_id: string;
  timestamp?: string | null;
  actor?: string | null;
  log_message: string;
  related_object_type?: string | null;
  temporal_relation: "before_anomaly" | "during_experiment" | "after_anomaly" | "unknown";
  correlation_assessment: string;
  is_causal_proven: boolean;
}

export interface RecommendedAction {
  id: string;
  approval_id?: string | null;
  action_type: string;
  title: string;
  reasoning: string;
  expected_impact: string;
  risk_note: string;
  supported_for_execution: boolean;
  approval_status: ApprovalStatus;
  execution_result?: Record<string, unknown> | null;
  verified_state?: Record<string, unknown> | null;
}

export interface AIExplanation {
  provider: string;
  model: string;
  requested_model?: string;
  actual_model?: string;
  status: "generated" | "fallback_deterministic" | "unavailable";
  fallback_used?: boolean;
  attempts_count?: number;
  error_category?: string | null;
  generated_at?: string | null;
  executive_summary: string;
  what_happened: string;
  uncertainty_notes: string[];
  implications: string[];
  recommended_next_steps: string[];
  error_detail?: string | null;
}

export interface ExperimentSummary {
  id: string;
  name: string;
  feature_name?: string | null;
  feature_id?: string | null;
  environment_key: string;
  environment_name: string;
  status: string;
  source_mode: SourceMode;
  started_at?: string | null;
  updated_at?: string | null;
  variant_count: number;
  metric_count: number;
  total_exposures?: number | null;
  has_results: boolean;
  has_exposures: boolean;
  missing_data_reasons: string[];
  scenario_tag?: string | null;
}

export interface FeatureSummary {
  id: string;
  name: string;
  description?: string | null;
  type?: string | null;
  project_id?: string | null;
  environment_key: string;
  environment_name: string;
  enabled: boolean | null;
  value: unknown;
  feature_state_id?: string | null;
  source_mode: SourceMode;
}

export interface FeaturesListResponse {
  mode: "live" | "demo" | "unconfigured";
  features: FeatureSummary[];
  warnings: string[];
}

export interface FeatureProposalCreateRequest {
  feature_id: string;
  environment_key: string;
  change_enabled: boolean;
  proposed_enabled: boolean | null;
  change_value: boolean;
  proposed_value: unknown;
  reason: string;
  requested_by?: string;
  mode?: "auto" | "live";
  include_ai_explanation?: boolean;
}

export interface FeatureProposalDecisionRequest {
  decision: "approve" | "reject";
  decision_note?: string;
  decided_by?: string;
}

export interface FeatureProposalResponse {
  id: string;
  project_id: string;
  feature_id: string;
  feature_name: string;
  feature_type?: string | null;
  environment_key: string;
  environment_name: string;
  feature_state_id?: string | null;
  source_mode: SourceMode;
  change_enabled: boolean;
  current_enabled: boolean | null;
  proposed_enabled: boolean | null;
  change_value: boolean;
  current_value: unknown;
  proposed_value: unknown;
  validation_status: FeatureProposalValidationStatus;
  validation_messages: string[];
  risk_level: RiskLevel;
  risk_factors: string[];
  ai_assessment?: AIExplanation | null;
  reason: string;
  requested_by: string;
  status: FeatureProposalStatus;
  decided_by?: string | null;
  decision_note?: string | null;
  decided_at?: string | null;
  execution_blocked_reason?: string | null;
  created_at: string;
}

export interface FeatureProposalsListResponse {
  proposals: FeatureProposalResponse[];
  total: number;
}

export interface FeatureProposalAnalyticsResponse {
  total: number;
  by_status: Record<FeatureProposalStatus, number>;
  by_risk: Record<RiskLevel, number>;
  scope: "full_dataset" | "paginated_sample" | "organization";
  scope_note: string;
}

export interface ExperimentDetail extends ExperimentSummary {
  description?: string | null;
  variants: VariantSummary[];
  metrics: MetricSummary[];
  feature_config: Record<string, unknown>;
  feature_versions: Record<string, unknown>[];
  audit_events: Record<string, unknown>[];
  raw_metadata: Record<string, unknown>;
  retrieved_sources: string[];
  unavailable_sources: string[];
}

export interface InvestigationResponse {
  id: string;
  experiment_id: string;
  experiment_name: string;
  feature_name?: string | null;
  environment_key: string;
  source_mode: SourceMode;
  status: string;
  trust_verdict: TrustVerdict;
  risk_level: RiskLevel;
  evidence_completeness_score: number;
  evidence_completeness_note: string;
  headline: string;
  created_at: string;
  retrieved_sources: string[];
  unavailable_sources: string[];
  steps: InvestigationStep[];
  variants: VariantSummary[];
  metrics: MetricSummary[];
  findings: Finding[];
  evidence_catalog: EvidenceItem[];
  config_correlations: ConfigChangeCorrelation[];
  unknowns_and_gaps: string[];
  recommendations: RecommendedAction[];
  ai_explanation: AIExplanation;
  statistical_summary: {
    total_exposures?: number;
    total_conversions?: number;
    srm?: {
      chi2_statistic: number;
      degrees_of_freedom: number;
      p_value: number;
      p_value_log10: number;
      p_value_display: string;
      is_imbalanced: boolean;
      max_deviation_pct: number;
    } | null;
    two_proportion_test?: {
      control: string | null;
      challenger: string | null;
      z_statistic: number;
      p_value: number;
      p_value_log10: number;
      p_value_display: string;
      relative_lift_pct: number | null;
      absolute_diff_pct: number;
      is_significant: boolean;
    } | null;
    estimated_required_per_arm?: number | null;
  };
}

export interface HistoryItem {
  id: string;
  experiment_id: string;
  experiment_name: string;
  environment_key: string;
  source_mode: SourceMode;
  trust_verdict: TrustVerdict;
  risk_level: RiskLevel;
  evidence_completeness_score: number;
  findings_count: number;
  pending_approvals: number;
  created_at: string;
}

export interface ConnectionTestResponse {
  connected: boolean;
  mode: "live" | "demo" | "unconfigured";
  status:
    | "connected"
    | "auth_failed"
    | "permission_denied"
    | "rate_limited"
    | "network_error"
    | "unconfigured"
    | "demo_ready";
  message: string;
  organisations_count?: number | null;
  projects_count?: number | null;
  environments_checked: string[];
  details: Record<string, unknown>;
}

export interface OverviewResponse {
  connection_status: ConnectionTestResponse;
  experiments_count: number;
  investigations_count: number;
  trust_distribution: Record<string, number>;
  risk_distribution: Record<string, number>;
  recent_investigations: HistoryItem[];
  top_findings: Array<{
    investigation_id: string;
    experiment_name: string;
    finding_type: string;
    severity: FindingSeverity;
    title: string;
    epistemic_status: EpistemicStatus;
  }>;
  pending_approvals_count: number;
  audit_events_count: number;
}

export interface ApprovalDecisionResponse {
  approval_id: string;
  investigation_id: string;
  action_type: string;
  status: ApprovalStatus;
  supported_for_execution: boolean;
  executed: boolean;
  message: string;
  execution_result?: Record<string, unknown> | null;
  verified_state?: Record<string, unknown> | null;
  decided_at: string;
}

export interface PublicSettingsStatus {
  app_env: string;
  demo_mode_enabled: boolean;
  allow_flagsmith_writes: boolean;
  flagsmith: {
    api_url: string;
    token_configured: boolean;
    organisation_id?: string | null;
    project_id?: string | null;
    environment_api_key_configured: boolean;
    environment_id?: string | null;
  };
  ai: {
    provider: string;
    model: string;
    credentials_configured: boolean;
    auto_fallback_enabled?: boolean;
    catalogue_cache_ttl_seconds?: number;
    last_successful_model?: string | null;
    current_status?: string;
    deterministic_fallback_active?: boolean;
    last_error_category?: string | null;
  };
  security?: {
    authentication_configured: boolean;
    authorization_enforced: boolean;
    tenant_isolation_enabled: boolean;
    identity_mode: string;
    production_ready: boolean;
    supported_roles_planned: string[];
    database_backend: string;
    warnings: string[];
  };
}

export interface DiscoveredModelInfo {
  name: string;
  display_name: string;
  tier: string;
  is_stable: boolean;
}

export interface AIModelsResponse {
  provider: string;
  configured_primary_model: string;
  auto_fallback_enabled: boolean;
  credentials_configured: boolean;
  from_cache: boolean;
  cache_expires_in_seconds: number;
  models: DiscoveredModelInfo[];
  error_category?: string | null;
  error_message?: string | null;
}

export interface AuditLogItem {
  id: string;
  event_type: string;
  actor: string;
  target_type: string;
  target_id: string;
  details_json: Record<string, unknown>;
  created_at: string;
}
