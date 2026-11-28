import type {
  AIModelsResponse,
  ApprovalDecisionResponse,
  AuditLogItem,
  ConnectionTestResponse,
  ExperimentDetail,
  ExperimentSummary,
  FeatureProposalAnalyticsResponse,
  FeatureProposalCreateRequest,
  FeatureProposalDecisionRequest,
  FeatureProposalResponse,
  FeatureProposalsListResponse,
  FeatureProposalStatus,
  FeaturesListResponse,
  HistoryItem,
  InvestigationResponse,
  ModePreference,
  OverviewResponse,
  PublicSettingsStatus,
} from "../types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || "";
let accessTokenProvider: (() => Promise<string>) | null = null;
let selectedOrganizationId: string | null = null;

export function configureApiAuth(provider: (() => Promise<string>) | null, organizationId: string | null) {
  accessTokenProvider = provider;
  selectedOrganizationId = organizationId;
}

export function selectApiOrganization(organizationId: string | null) {
  selectedOrganizationId = organizationId;
}

export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Content-Type", "application/json");
  if (accessTokenProvider) {
    const token = await accessTokenProvider();
    if (token && token.trim()) {
      headers.set("Authorization", `Bearer ${token.trim()}`);
    }
  }
  if (selectedOrganizationId) headers.set("X-Organization-Id", selectedOrganizationId);
  const resp = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });

  const text = await resp.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = text;
  }

  if (!resp.ok) {
    const detail = (
      parsed as {
        detail?:
          | { message?: string; code?: string }
          | Array<{ loc?: Array<string | number>; msg?: string; type?: string }>
          | string;
      } | null
    )?.detail;

    const authCode = typeof detail === "object" && detail !== null && !Array.isArray(detail) ? detail.code : undefined;
    if (resp.status === 401 || authCode === "invalid_access_token" || authCode === "missing_bearer_token") {
      window.dispatchEvent(new Event("flagpilot-session-expired"));
    }

    if (Array.isArray(detail)) {
      const formatted = detail
        .map((item) => {
          if (!item || typeof item !== "object") return String(item || "");
          const locParts = Array.isArray(item.loc)
            ? item.loc.filter((part) => part !== "body" && part !== "query" && part !== "path")
            : [];
          const field = locParts.length > 0 ? `${locParts.join(".")}: ` : "";
          return `${field}${item.msg || "Invalid value"}`;
        })
        .filter(Boolean)
        .join("; ");
      throw new ApiError(
        formatted || `Validation failed (${resp.status})`,
        resp.status,
        "validation_error"
      );
    }

    if (typeof detail === "object" && detail !== null) {
      throw new ApiError(detail.message || `Request failed (${resp.status})`, resp.status, detail.code);
    }
    throw new ApiError(
      typeof detail === "string" ? detail : `Request failed with HTTP ${resp.status}`,
      resp.status
    );
  }

  return parsed as T;
}

export const apiClient = {
  getHealth: () =>
    request<{
      status: string;
      service: string;
      flagsmith_configured: boolean;
      demo_mode_enabled: boolean;
      ai_provider: string;
      ai_credentials_configured: boolean;
    }>("/api/health"),

  getCurrentUser: () => request<{ id: string; sub: string; email: string | null; display_name: string | null; is_active: boolean }>("/api/auth/me"),
  listOrganizations: () => request<Array<{ id: string; slug: string; name: string; role: "owner" | "admin" | "member"; membership_id: string }>>("/api/organizations"),
  listOrganizationMembers: () => request<Array<{ id: string; user_id: string; auth0_sub: string; email: string | null; display_name: string | null; role: "owner" | "admin" | "member"; status: "active" | "disabled" }>>("/api/organization/members"),
  addOrganizationMember: (auth0_sub: string, role: "owner" | "admin" | "member") => request("/api/organization/members", { method: "POST", body: JSON.stringify({ auth0_sub, role }) }),
  updateOrganizationMember: (id: string, patch: { role?: "owner" | "admin" | "member"; status?: "active" | "disabled" }) => request(`/api/organization/members/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(patch) }),

  getSettings: () => request<PublicSettingsStatus>("/api/settings"),

  getAIModels: (refresh = false) =>
    request<AIModelsResponse>(`/api/ai/models?refresh=${refresh ? "true" : "false"}`),

  testConnection: (mode: ModePreference = "auto", environmentApiKey?: string, projectId?: string) =>
    request<ConnectionTestResponse>("/api/connection/test", {
      method: "POST",
      body: JSON.stringify({
        mode,
        environment_api_key: environmentApiKey || null,
        project_id: projectId || null,
      }),
    }),

  getOverview: (mode: ModePreference = "auto") =>
    request<OverviewResponse>(`/api/overview?mode=${encodeURIComponent(mode)}`),

  listExperiments: (mode: ModePreference = "auto", environmentKey?: string) => {
    const params = new URLSearchParams({ mode });
    if (environmentKey) params.set("environment_key", environmentKey);
    return request<{
      mode: "live" | "demo" | "unconfigured";
      experiments: ExperimentSummary[];
      warnings: string[];
    }>(`/api/experiments?${params.toString()}`);
  },

  listFeatures: (mode: ModePreference = "auto", environmentKey?: string) => {
    const params = new URLSearchParams({ mode });
    if (environmentKey) params.set("environment_key", environmentKey);
    return request<FeaturesListResponse>(`/api/features?${params.toString()}`);
  },

  createFeatureProposal: (payload: FeatureProposalCreateRequest) =>
    request<FeatureProposalResponse>("/api/feature-proposals", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listFeatureProposals: (options?: {
    status?: FeatureProposalStatus;
    featureId?: string;
    environmentKey?: string;
    limit?: number;
    offset?: number;
  }) => {
    const params = new URLSearchParams();
    if (options?.status) params.set("status", options.status);
    if (options?.featureId) params.set("feature_id", options.featureId);
    if (options?.environmentKey) params.set("environment_key", options.environmentKey);
    if (options?.limit !== undefined) params.set("limit", String(options.limit));
    if (options?.offset !== undefined) params.set("offset", String(options.offset));
    const qs = params.toString();
    return request<FeatureProposalsListResponse>(
      qs ? `/api/feature-proposals?${qs}` : "/api/feature-proposals"
    );
  },

  getFeatureProposal: (proposalId: string) =>
    request<FeatureProposalResponse>(
      `/api/feature-proposals/${encodeURIComponent(proposalId)}`
    ),

  decideFeatureProposal: (proposalId: string, payload: FeatureProposalDecisionRequest) =>
    request<FeatureProposalResponse>(
      `/api/feature-proposals/${encodeURIComponent(proposalId)}/decide`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  getFeatureProposalAnalytics: () =>
    request<FeatureProposalAnalyticsResponse>("/api/feature-proposals/analytics"),

  getExperiment: (id: string, mode: ModePreference = "auto", environmentKey?: string) => {
    const params = new URLSearchParams({ mode });
    if (environmentKey) params.set("environment_key", environmentKey);
    return request<ExperimentDetail>(`/api/experiments/${encodeURIComponent(id)}?${params.toString()}`);
  },

  createInvestigation: (
    experimentId: string,
    mode: ModePreference = "auto",
    environmentKey?: string,
    includeAiExplanation = true
  ) =>
    request<InvestigationResponse>("/api/investigations", {
      method: "POST",
      body: JSON.stringify({
        experiment_id: experimentId,
        environment_key: environmentKey || null,
        mode,
        include_ai_explanation: includeAiExplanation,
      }),
    }),

  getInvestigation: (id: string) =>
    request<InvestigationResponse>(`/api/investigations/${encodeURIComponent(id)}`),

  decideApproval: (
    investigationId: string,
    approvalId: string,
    decision: "approve" | "reject",
    decisionNote: string,
    decidedBy = "operator"
  ) =>
    request<ApprovalDecisionResponse>(`/api/investigations/${encodeURIComponent(investigationId)}/approve`, {
      method: "POST",
      body: JSON.stringify({
        approval_id: approvalId,
        decision,
        decision_note: decisionNote,
        decided_by: decidedBy,
      }),
    }),

  getHistory: (limit = 50) => request<HistoryItem[]>(`/api/history?limit=${limit}`),

  getAuditLogs: (
    limit = 50,
    options?: { targetType?: string; eventType?: string }
  ) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (options?.targetType) params.set("target_type", options.targetType);
    if (options?.eventType) params.set("event_type", options.eventType);
    return request<AuditLogItem[]>(`/api/audit-logs?${params.toString()}`);
  },

  logout: async () => {
    try {
      await request<{ status: string; sub?: string }>("/api/auth/logout", {
        method: "POST",
      });
    } catch {
      // Invalidation proceeds even if network drops or token is already revoked
    } finally {
      configureApiAuth(null, null);
      selectApiOrganization(null);
    }
  },
};
