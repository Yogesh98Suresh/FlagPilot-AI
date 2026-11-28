import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  FileText,
  Flag,
  HelpCircle,
  Plus,
  RefreshCw,
  Search,
  Settings as SettingsIcon,
  ShieldAlert,
  ToggleLeft,
  ToggleRight,
  WifiOff,
  X,
} from "lucide-react";
import { ApiError, apiClient } from "../api/client";
import { DepthCard } from "../components/DepthCard";
import { FeatureProposalModal } from "../components/FeatureProposalModal";
import { FeatureProposalsPanel } from "../components/FeatureProposalsPanel";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import type {
  FeatureProposalResponse,
  FeatureSummary,
  ModePreference,
} from "../types";
import { formatFeatureValue } from "../utils/featureValues";

interface FeaturesPageProps {
  modePreference: ModePreference;
  onOpenSettings: () => void;
  onModeChange?: (mode: ModePreference) => void;
  canDecide?: boolean;
}

type StatusFilter = "all" | "enabled" | "disabled" | "unavailable";
type FeaturesSubView = "catalogue" | "proposals";
type ProposalStatusFilter = "all" | "pending" | "approved" | "rejected";

interface ErrorBannerState {
  kind: "unconfigured" | "auth" | "rate_limit" | "network";
  title: string;
  message: string;
  guidance: string;
  statusCode?: number;
}

function getFeatureRowKey(feature: FeatureSummary): string {
  return `${feature.id}::${feature.environment_key || feature.environment_name || "default"}::${
    feature.feature_state_id ?? ""
  }`;
}

function getEnvironmentKey(feature: FeatureSummary): string {
  return feature.environment_key || feature.environment_name || "__unassigned__";
}

function getEnvironmentLabel(feature: FeatureSummary): string {
  return feature.environment_name || feature.environment_key || "Unassigned";
}

function classifyError(err: unknown): ErrorBannerState {
  if (err instanceof ApiError) {
    if (err.status === 503 || err.code === "unconfigured") {
      return {
        kind: "unconfigured",
        title: "Flagsmith Live Credentials Not Configured",
        message: err.message,
        guidance:
          "Set FLAGSMITH_API_TOKEN and FLAGSMITH_PROJECT_ID in backend/.env, restart the backend if needed, and verify connectivity in Settings.",
        statusCode: err.status,
      };
    }
    if (
      err.status === 401 ||
      err.status === 403 ||
      err.code === "auth_failed" ||
      err.code === "permission_denied"
    ) {
      return {
        kind: "auth",
        title: "Flagsmith Authentication or Permission Error",
        message: err.message,
        guidance:
          "Check that FLAGSMITH_API_TOKEN has read access to the configured project in Settings and that your token has not expired.",
        statusCode: err.status,
      };
    }
    if (err.status === 429 || err.code === "rate_limited") {
      return {
        kind: "rate_limit",
        title: "Flagsmith Rate Limit Reached",
        message: err.message,
        guidance: "Flagsmith temporarily throttled read requests. Wait a moment and retry.",
        statusCode: err.status,
      };
    }
    return {
      kind: "network",
      title: `Feature Catalogue Request Failed (HTTP ${err.status})`,
      message: err.message,
      guidance:
        "Ensure the local FlagPilot backend is running and reachable, then retry loading the catalogue.",
      statusCode: err.status,
    };
  }

  return {
    kind: "network",
    title: "Network or Backend Connection Error",
    message: err instanceof Error ? err.message : "Failed to load Flagsmith feature catalogue.",
    guidance:
      "Confirm the FastAPI backend is running on the configured port (8017 by default in Vite proxy) and retry.",
  };
}

function FeatureStatusBadge({ enabled }: { enabled: boolean | null }) {
  if (enabled === true) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-[#B7FF3C]/35 bg-[#B7FF3C]/12 px-2.5 py-0.5 text-xs font-semibold text-[#B7FF3C]">
        <CheckCircle2 className="h-3 w-3" />
        Enabled
      </span>
    );
  }
  if (enabled === false) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-[#FF786E]/35 bg-[#FF786E]/12 px-2.5 py-0.5 text-xs font-medium text-[#FF786E]">
        <ToggleLeft className="h-3 w-3" />
        Disabled
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/8 px-2.5 py-0.5 text-xs font-medium text-[#A6AEA9]">
      <HelpCircle className="h-3 w-3" />
      Unavailable
    </span>
  );
}

export function FeaturesPage({
  modePreference,
  onOpenSettings,
  onModeChange,
  canDecide = true,
}: FeaturesPageProps) {
  const [features, setFeatures] = useState<FeatureSummary[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [effectiveMode, setEffectiveMode] = useState<"live" | "demo" | "unconfigured" | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [errorState, setErrorState] = useState<ErrorBannerState | null>(null);

  const [query, setQuery] = useState("");
  const [environmentFilter, setEnvironmentFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [selectedKey, setSelectedKey] = useState<string | null>(null);

  const [subView, setSubView] = useState<FeaturesSubView>("catalogue");
  const [proposalModalOpen, setProposalModalOpen] = useState(false);

  const [proposals, setProposals] = useState<FeatureProposalResponse[]>([]);
  const [pendingProposalsTotal, setPendingProposalsTotal] = useState<number>(0);
  const [proposalsLoading, setProposalsLoading] = useState<boolean>(false);
  const [proposalsRefreshing, setProposalsRefreshing] = useState<boolean>(false);
  const [proposalsError, setProposalsError] = useState<string | null>(null);
  const [proposalStatusFilter, setProposalStatusFilter] = useState<ProposalStatusFilter>("all");
  const [selectedProposalId, setSelectedProposalId] = useState<string | null>(null);
  const [proposalSuccessBanner, setProposalSuccessBanner] = useState<string | null>(null);

  const requestSeqRef = useRef(0);
  const proposalsSeqRef = useRef(0);

  const fetchProposals = useCallback(
    async (options?: { isRefresh?: boolean }) => {
      const seq = ++proposalsSeqRef.current;
      if (options?.isRefresh) {
        setProposalsRefreshing(true);
      } else {
        setProposalsLoading(true);
      }
      setProposalsError(null);

      try {
        const [listRes, pendingRes] = await Promise.all([
          apiClient.listFeatureProposals({
            status: proposalStatusFilter === "all" ? undefined : proposalStatusFilter,
            limit: 50,
          }),
          apiClient.listFeatureProposals({ status: "pending", limit: 1 }),
        ]);
        if (proposalsSeqRef.current !== seq) return;
        setProposals(listRes.proposals || []);
        setPendingProposalsTotal(typeof pendingRes.total === "number" ? pendingRes.total : 0);
      } catch (err) {
        if (proposalsSeqRef.current !== seq) return;
        setProposalsError(
          err instanceof Error ? err.message : "Failed to load feature change proposals."
        );
      } finally {
        if (proposalsSeqRef.current === seq) {
          setProposalsLoading(false);
          setProposalsRefreshing(false);
        }
      }
    },
    [proposalStatusFilter]
  );

  const fetchCatalogue = useCallback(
    async (options?: { isRefresh?: boolean; clearExisting?: boolean }) => {
      const requestId = ++requestSeqRef.current;
      const isRefresh = Boolean(options?.isRefresh);

      if (options?.clearExisting) {
        setFeatures([]);
        setWarnings([]);
        setEffectiveMode(null);
        setSelectedKey(null);
      }

      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setErrorState(null);

      try {
        const res = await apiClient.listFeatures(modePreference);
        if (requestSeqRef.current !== requestId) return;

        setEffectiveMode(res.mode);
        setWarnings(res.warnings || []);

        if (res.mode === "live") {
          setFeatures(res.features || []);
        } else {
          // Demo / unconfigured modes never carry live features
          setFeatures([]);
        }
      } catch (err) {
        if (requestSeqRef.current !== requestId) return;
        // Never show stale live features after a failed fetch or mode switch
        setFeatures([]);
        setWarnings([]);
        setEffectiveMode(null);
        setSelectedKey(null);
        setErrorState(classifyError(err));
      } finally {
        if (requestSeqRef.current === requestId) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [modePreference]
  );

  useEffect(() => {
    setEnvironmentFilter("all");
    fetchCatalogue({ isRefresh: false, clearExisting: true });
  }, [fetchCatalogue]);

  useEffect(() => {
    fetchProposals({ isRefresh: false });
  }, [fetchProposals]);

  const environments = useMemo(() => {
    const map = new Map<string, string>();
    for (const feature of features) {
      const key = getEnvironmentKey(feature);
      const label = getEnvironmentLabel(feature);
      if (!map.has(key)) {
        map.set(key, label);
      }
    }
    return Array.from(map.entries())
      .map(([key, label]) => ({ key, label }))
      .sort((a, b) => a.label.localeCompare(b.label));
  }, [features]);

  const counts = useMemo(() => {
    let enabled = 0;
    let disabled = 0;
    let unavailable = 0;
    for (const f of features) {
      if (f.enabled === true) enabled += 1;
      else if (f.enabled === false) disabled += 1;
      else unavailable += 1;
    }
    return {
      total: features.length,
      enabled,
      disabled,
      unavailable,
    };
  }, [features]);

  const filteredFeatures = useMemo(() => {
    const q = query.trim().toLowerCase();
    return features.filter((feature) => {
      if (q) {
        const nameMatch = feature.name.toLowerCase().includes(q);
        const descMatch = (feature.description || "").toLowerCase().includes(q);
        if (!nameMatch && !descMatch) return false;
      }

      if (environmentFilter !== "all" && getEnvironmentKey(feature) !== environmentFilter) {
        return false;
      }

      if (statusFilter === "enabled" && feature.enabled !== true) return false;
      if (statusFilter === "disabled" && feature.enabled !== false) return false;
      if (statusFilter === "unavailable" && feature.enabled !== null) return false;

      return true;
    });
  }, [features, query, environmentFilter, statusFilter]);

  const selectedFeature = useMemo(() => {
    if (filteredFeatures.length === 0) return null;
    if (selectedKey) {
      const match = filteredFeatures.find((f) => getFeatureRowKey(f) === selectedKey);
      if (match) return match;
    }
    return filteredFeatures[0];
  }, [filteredFeatures, selectedKey]);

  const hasActiveFilters =
    query.trim().length > 0 || environmentFilter !== "all" || statusFilter !== "all";

  const clearFilters = () => {
    setQuery("");
    setEnvironmentFilter("all");
    setStatusFilter("all");
  };

  const selectedFormattedValue = selectedFeature ? formatFeatureValue(selectedFeature.value) : null;
  const canProposeChange =
    effectiveMode === "live" &&
    modePreference !== "demo" &&
    Boolean(selectedFeature?.environment_key.trim());

  const handleProposalCreated = (created: FeatureProposalResponse) => {
    setProposalModalOpen(false);
    setProposalStatusFilter("all");
    setSelectedProposalId(created.id);
    setProposalSuccessBanner(
      `Proposal ${created.id} created for '${created.feature_name}' (${created.risk_level} risk). Human sign-off required; no Flagsmith write occurred.`
    );
    setSubView("proposals");
    fetchProposals({ isRefresh: true });
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-display text-3xl sm:text-4xl font-bold text-white tracking-[-0.025em]">
              Feature Catalogue
            </h1>
            {subView === "catalogue" && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-white/12 bg-[#0B0E0D] px-3 py-1 font-mono text-xs text-[#A6AEA9]">
                <Flag className="h-3.5 w-3.5 text-[#B7FF3C]" />
                {loading
                  ? "Loading..."
                  : `${filteredFeatures.length}${
                      filteredFeatures.length !== counts.total ? ` / ${counts.total}` : ""
                    } ${counts.total === 1 && filteredFeatures.length === 1 ? "feature" : "features"}`}
              </span>
            )}
          </div>
          <p className="text-sm text-[#A6AEA9] mt-1">
            Read-only Flagsmith feature definitions, environment states, and audited change proposals across your project.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          {effectiveMode && (
            <span
              className={`rounded-lg border px-2.5 py-1.5 font-mono text-xs uppercase ${
                effectiveMode === "live"
                  ? "border-[#B7FF3C]/30 bg-[#B7FF3C]/10 text-[#B7FF3C]"
                  : effectiveMode === "demo"
                  ? "border-amber-400/30 bg-amber-400/10 text-amber-300"
                  : "border-[#FF786E]/35 bg-[#FF786E]/10 text-[#FF786E]"
              }`}
            >
              Mode: {effectiveMode}
            </span>
          )}
          {subView === "catalogue" && (
            <button
              type="button"
              disabled={loading || refreshing}
              onClick={() => fetchCatalogue({ isRefresh: true, clearExisting: false })}
              className="inline-flex items-center gap-2 rounded-xl border border-white/12 bg-[#111613] px-3.5 py-2 text-xs font-semibold text-white hover:border-[#B7FF3C]/45 disabled:opacity-60 transition-colors cursor-pointer"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading || refreshing ? "animate-spin text-[#B7FF3C]" : ""}`} />
              {refreshing ? "Refreshing..." : "Refresh"}
            </button>
          )}
        </div>
      </div>

      {/* Sub-view Toggle: Catalogue | Change Proposals */}
      <div
        className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-white/10 bg-[#0B0E0D] p-1"
        role="tablist"
        aria-label="Features workspace views"
      >
        <button
          type="button"
          role="tab"
          aria-selected={subView === "catalogue"}
          onClick={() => setSubView("catalogue")}
          className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-medium transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
            subView === "catalogue"
              ? "bg-[#B7FF3C] text-[#050606] font-semibold"
              : "text-[#A6AEA9] hover:text-white"
          }`}
        >
          <Flag className="h-3.5 w-3.5" aria-hidden="true" />
          Catalogue
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={subView === "proposals"}
          onClick={() => setSubView("proposals")}
          className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-medium transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
            subView === "proposals"
              ? "bg-[#B7FF3C] text-[#050606] font-semibold"
              : "text-[#A6AEA9] hover:text-white"
          }`}
        >
          <FileText className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Change Proposals</span>
          <span
            className={`rounded-full px-2 py-0.5 font-mono text-[11px] ${
              subView === "proposals"
                ? "bg-[#050606]/20 text-[#050606]"
                : pendingProposalsTotal > 0
                ? "bg-amber-400/20 text-amber-300"
                : "bg-white/10 text-[#A6AEA9]"
            }`}
          >
            {pendingProposalsTotal}
          </span>
        </button>
      </div>

      {subView === "proposals" ? (
        <FeatureProposalsPanel
          proposals={proposals}
          pendingTotal={pendingProposalsTotal}
          loading={proposalsLoading}
          refreshing={proposalsRefreshing}
          error={proposalsError}
          selectedProposalId={selectedProposalId}
          statusFilter={proposalStatusFilter}
          successBanner={proposalSuccessBanner}
          onDismissSuccess={() => setProposalSuccessBanner(null)}
          onSelectProposal={setSelectedProposalId}
          onChangeStatusFilter={setProposalStatusFilter}
          onRefresh={() => fetchProposals({ isRefresh: true })}
          onProposalUpdated={(updated) => {
            setSelectedProposalId(updated.id);
            fetchProposals({ isRefresh: true });
          }}
          canDecide={canDecide}
        />
      ) : (
        <>
      {/* Summary Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <DepthCard className="p-4 sm:p-5">
          <div className="flex items-center justify-between text-xs font-medium text-[#A6AEA9]">
            <span>Total Features</span>
            <Flag className="h-4 w-4 text-[#A6AEA9]" />
          </div>
          <div className="mt-2 font-display text-3xl font-bold text-white tabular-nums">
            {counts.total}
          </div>
          <p className="mt-1 text-xs text-[#A6AEA9]">Flag entries in current response</p>
        </DepthCard>

        <DepthCard className="p-4 sm:p-5">
          <div className="flex items-center justify-between text-xs font-medium text-[#A6AEA9]">
            <span>Enabled</span>
            <ToggleRight className="h-4 w-4 text-[#B7FF3C]" />
          </div>
          <div className="mt-2 font-display text-3xl font-bold text-[#B7FF3C] tabular-nums">
            {counts.enabled}
          </div>
          <p className="mt-1 text-xs text-[#A6AEA9]">
            Explicitly active (<code className="font-mono text-white/80">enabled: true</code>)
          </p>
        </DepthCard>

        <DepthCard className="p-4 sm:p-5">
          <div className="flex items-center justify-between text-xs font-medium text-[#A6AEA9]">
            <span>Disabled</span>
            <ToggleLeft className="h-4 w-4 text-[#FF786E]" />
          </div>
          <div className="mt-2 font-display text-3xl font-bold text-[#FF786E] tabular-nums">
            {counts.disabled}
          </div>
          <p className="mt-1 text-xs text-[#A6AEA9]">
            Explicitly off (<code className="font-mono text-white/80">enabled: false</code>)
          </p>
        </DepthCard>

        <DepthCard className="p-4 sm:p-5">
          <div className="flex items-center justify-between text-xs font-medium text-[#A6AEA9]">
            <span>Unavailable States</span>
            <HelpCircle className="h-4 w-4 text-[#A6AEA9]" />
          </div>
          <div className="mt-2 font-display text-3xl font-bold text-white tabular-nums">
            {counts.unavailable}
          </div>
          <p className="mt-1 text-xs text-[#A6AEA9]">
            Environment state unknown (<code className="font-mono text-white/80">null</code>)
          </p>
        </DepthCard>
      </div>

      {/* API Warnings Banner */}
      {warnings.length > 0 && effectiveMode === "live" && (
        <div className="rounded-xl border border-[#B7FF3C]/25 bg-[#B7FF3C]/8 px-4 py-3 text-xs text-[#B7FF3C] flex items-start gap-2.5">
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
          <div className="space-y-1">
            {warnings.map((w, idx) => (
              <p key={idx}>{w}</p>
            ))}
          </div>
        </div>
      )}

      {/* Initial Loading State */}
      {loading ? (
        <LoadingSkeleton rows={4} />
      ) : errorState ? (
        /* Error Handling Card */
        <DepthCard variant="coral" className="p-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
            <div className="flex items-start gap-3">
              {errorState.kind === "network" ? (
                <WifiOff className="h-5 w-5 text-[#FF786E] shrink-0 mt-0.5" />
              ) : (
                <ShieldAlert className="h-5 w-5 text-[#FF786E] shrink-0 mt-0.5" />
              )}
              <div className="space-y-1.5">
                <h2 className="font-display text-xl font-bold text-white">{errorState.title}</h2>
                <p className="text-sm text-[#FF786E]">{errorState.message}</p>
                <p className="text-xs text-[#A6AEA9] max-w-2xl">{errorState.guidance}</p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5 shrink-0">
              <button
                type="button"
                onClick={() => fetchCatalogue({ isRefresh: false, clearExisting: false })}
                className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] transition-colors cursor-pointer"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Retry
              </button>
              {(errorState.kind === "unconfigured" || errorState.kind === "auth") && (
                <button
                  type="button"
                  onClick={onOpenSettings}
                  className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-[#050606] px-4 py-2 text-xs font-medium text-white hover:border-[#B7FF3C]/40 transition-colors cursor-pointer"
                >
                  <SettingsIcon className="h-3.5 w-3.5" />
                  Open Settings
                </button>
              )}
            </div>
          </div>
        </DepthCard>
      ) : effectiveMode === "demo" ? (
        /* Demo Mode Informational Card */
        <DepthCard className="p-6 sm:p-7 space-y-4 border-amber-400/25">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div className="space-y-1.5 max-w-2xl">
              <div className="inline-flex items-center gap-2 rounded-full border border-amber-400/30 bg-amber-400/10 px-3 py-1 text-xs font-medium text-amber-300">
                <AlertCircle className="h-3.5 w-3.5" />
                Demo Sandbox Active
              </div>
              <h2 className="font-display text-xl font-bold text-white">
                Feature Catalogue is Live-Only
              </h2>
              <p className="text-sm text-[#A6AEA9]">
                {warnings[0] ||
                  "The feature catalogue is live-only; demo mode does not simulate project feature flags."}
              </p>
              <p className="text-xs text-[#A6AEA9]">
                Switch the global mode selector in the top bar to <span className="font-mono text-white">Live</span> (or{" "}
                <span className="font-mono text-white">Auto</span> with Flagsmith credentials configured in{" "}
                <span className="font-mono text-white">backend/.env</span>) to browse your live Flagsmith feature flags.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5 shrink-0">
              {onModeChange && (
                <button
                  type="button"
                  onClick={() => onModeChange("live")}
                  className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] transition-colors cursor-pointer"
                >
                  Switch to Live Mode
                </button>
              )}
              <button
                type="button"
                onClick={onOpenSettings}
                className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-[#050606] px-4 py-2 text-xs font-medium text-white hover:border-[#B7FF3C]/40 transition-colors cursor-pointer"
              >
                <SettingsIcon className="h-3.5 w-3.5" />
                Check Settings
              </button>
            </div>
          </div>
        </DepthCard>
      ) : effectiveMode === "unconfigured" ? (
        /* Backend returned unconfigured (mode=auto with token missing and demo disabled) */
        <DepthCard variant="coral" className="p-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="space-y-1.5 max-w-2xl">
              <h2 className="font-display text-xl font-bold text-white">
                Flagsmith Integration Not Configured
              </h2>
              <p className="text-sm text-[#FF786E]">
                {warnings[0] || "FLAGSMITH_API_TOKEN is not configured and demo mode is disabled."}
              </p>
              <p className="text-xs text-[#A6AEA9]">
                Configure <span className="font-mono text-white">FLAGSMITH_API_TOKEN</span> and{" "}
                <span className="font-mono text-white">FLAGSMITH_PROJECT_ID</span> in{" "}
                <span className="font-mono text-white">backend/.env</span>, then test the connection in Settings.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5 shrink-0">
              <button
                type="button"
                onClick={onOpenSettings}
                className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] transition-colors cursor-pointer"
              >
                <SettingsIcon className="h-3.5 w-3.5" />
                Configure in Settings
              </button>
              <button
                type="button"
                onClick={() => fetchCatalogue({ isRefresh: false, clearExisting: false })}
                className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-[#050606] px-4 py-2 text-xs font-medium text-white hover:border-[#B7FF3C]/40 transition-colors cursor-pointer"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Retry
              </button>
            </div>
          </div>
        </DepthCard>
      ) : counts.total === 0 ? (
        /* Empty Live Catalogue */
        <DepthCard className="py-12 px-6 text-center space-y-3">
          <Flag className="h-8 w-8 text-[#A6AEA9] mx-auto" />
          <h2 className="font-display text-xl font-semibold text-white">No features returned by Flagsmith</h2>
          <p className="text-sm text-[#A6AEA9] max-w-md mx-auto">
            The connected Flagsmith project returned an empty feature catalogue.
          </p>
          <div className="pt-1">
            <button
              type="button"
              onClick={() => fetchCatalogue({ isRefresh: true, clearExisting: false })}
              className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-[#050606] px-4 py-2 text-xs font-medium text-white hover:border-[#B7FF3C]/40 cursor-pointer"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh Catalogue
            </button>
          </div>
        </DepthCard>
      ) : (
        /* Main Search/Filter Toolbar + Table + Detail Inspector */
        <div className="space-y-5">
          {/* Search & Filters */}
          <DepthCard className="p-4">
            <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-3">
              <div className="flex flex-col sm:flex-row sm:items-center gap-3 flex-1">
                {/* Search input */}
                <div className="relative flex-1 max-w-md">
                  <Search className="h-4 w-4 text-[#A6AEA9] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Search features by name or description..."
                    aria-label="Search features by name or description"
                    className="w-full rounded-xl border border-white/10 bg-[#050606] pl-9 pr-4 py-2 text-sm text-white placeholder:text-[#A6AEA9]/60 focus:border-[#B7FF3C]/60 focus:outline-none"
                  />
                </div>

                {/* Environment select */}
                <div className="flex items-center gap-2">
                  <label htmlFor="feature-env-filter" className="text-xs text-[#A6AEA9] whitespace-nowrap">
                    Environment
                  </label>
                  <select
                    id="feature-env-filter"
                    value={environmentFilter}
                    onChange={(e) => setEnvironmentFilter(e.target.value)}
                    className="rounded-xl border border-white/10 bg-[#050606] px-3 py-2 text-xs text-white focus:border-[#B7FF3C]/60 focus:outline-none min-w-[160px]"
                  >
                    <option value="all">All Environments ({environments.length})</option>
                    {environments.map((env) => (
                      <option key={env.key} value={env.key}>
                        {env.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Status segmented filter + clear */}
              <div className="flex flex-wrap items-center gap-2">
                <div
                  className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-white/10 bg-[#050606] p-1"
                  role="group"
                  aria-label="Filter features by status"
                >
                  {(
                    [
                      { id: "all", label: "All" },
                      { id: "enabled", label: "Enabled" },
                      { id: "disabled", label: "Disabled" },
                      { id: "unavailable", label: "Unavailable" },
                    ] as Array<{ id: StatusFilter; label: string }>
                  ).map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      aria-pressed={statusFilter === item.id}
                      onClick={() => setStatusFilter(item.id)}
                      className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                        statusFilter === item.id
                          ? "bg-[#B7FF3C] text-[#050606] font-semibold"
                          : "text-[#A6AEA9] hover:text-white"
                      }`}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>

                {hasActiveFilters && (
                  <button
                    type="button"
                    onClick={clearFilters}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-white/12 bg-[#050606] px-3 py-2 text-xs font-medium text-[#A6AEA9] hover:text-white hover:border-white/25 transition-colors cursor-pointer"
                  >
                    <X className="h-3.5 w-3.5" />
                    Clear filters
                  </button>
                )}
              </div>
            </div>
          </DepthCard>

          {filteredFeatures.length === 0 ? (
            <DepthCard className="py-10 px-6 text-center space-y-3">
              <Search className="h-7 w-7 text-[#A6AEA9] mx-auto" />
              <h3 className="font-display text-lg font-semibold text-white">
                No matching features found
              </h3>
              <p className="text-sm text-[#A6AEA9]">
                Adjust your search query, environment, or status filter to inspect available flags.
              </p>
              <div>
                <button
                  type="button"
                  onClick={clearFilters}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] transition-colors cursor-pointer"
                >
                  Clear filters
                </button>
              </div>
            </DepthCard>
          ) : (
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
              {/* Feature Table (Desktop & Tablet) + Mobile List */}
              <div className="xl:col-span-8">
                <DepthCard className="p-0 sm:p-0 overflow-hidden">
                  <div className="hidden md:block overflow-x-auto">
                    <table className="w-full text-left text-xs border-collapse">
                      <thead className="border-b border-white/10 bg-[#050606]/80 text-[#A6AEA9]">
                        <tr>
                          <th className="px-4 py-3 font-medium">Feature Name</th>
                          <th className="px-4 py-3 font-medium">Description</th>
                          <th className="px-4 py-3 font-medium">Type</th>
                          <th className="px-4 py-3 font-medium">Environment</th>
                          <th className="px-4 py-3 font-medium">Status</th>
                          <th className="px-4 py-3 font-medium">Value</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/8">
                        {filteredFeatures.map((feature) => {
                          const rowKey = getFeatureRowKey(feature);
                          const isSelected =
                            selectedFeature && getFeatureRowKey(selectedFeature) === rowKey;
                          const valInfo = formatFeatureValue(feature.value);

                          return (
                            <tr
                              key={rowKey}
                              onClick={() => setSelectedKey(rowKey)}
                              onKeyDown={(e) => {
                                if (e.key === "Enter" || e.key === " ") {
                                  e.preventDefault();
                                  setSelectedKey(rowKey);
                                }
                              }}
                              tabIndex={0}
                              data-selected={isSelected ? "true" : "false"}
                              aria-label={`Inspect feature ${feature.name} in ${getEnvironmentLabel(feature)}`}
                              className={`cursor-pointer transition-colors focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#B7FF3C] ${
                                isSelected
                                  ? "bg-[#B7FF3C]/[0.08]"
                                  : "hover:bg-white/[0.03]"
                              }`}
                            >
                              <td className="px-4 py-3.5 align-top">
                                <div className="font-mono text-sm font-semibold text-white">
                                  {feature.name}
                                </div>
                                <div className="font-mono text-[11px] text-[#A6AEA9] mt-0.5">
                                  ID: {feature.id}
                                </div>
                              </td>
                              <td className="px-4 py-3.5 align-top max-w-[240px]">
                                <p className="text-xs text-[#A6AEA9] line-clamp-2">
                                  {feature.description && feature.description.trim()
                                    ? feature.description
                                    : "—"}
                                </p>
                              </td>
                              <td className="px-4 py-3.5 align-top whitespace-nowrap">
                                <span className="inline-block rounded-md border border-white/10 bg-[#050606] px-2 py-0.5 font-mono text-[11px] text-[#A6AEA9]">
                                  {feature.type || "Unknown"}
                                </span>
                              </td>
                              <td className="px-4 py-3.5 align-top whitespace-nowrap">
                                <span className="text-xs font-medium text-white">
                                  {getEnvironmentLabel(feature)}
                                </span>
                              </td>
                              <td className="px-4 py-3.5 align-top whitespace-nowrap">
                                <FeatureStatusBadge enabled={feature.enabled} />
                              </td>
                              <td className="px-4 py-3.5 align-top max-w-[180px]">
                                <code
                                  className={`block truncate font-mono text-xs ${
                                    valInfo.isEmptyString
                                      ? "text-[#A6AEA9] italic"
                                      : "text-white"
                                  }`}
                                  title={valInfo.full}
                                >
                                  {valInfo.preview}
                                </code>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>

                  {/* Mobile Card List */}
                  <div className="md:hidden divide-y divide-white/8">
                    {filteredFeatures.map((feature) => {
                      const rowKey = getFeatureRowKey(feature);
                      const isSelected =
                        selectedFeature && getFeatureRowKey(selectedFeature) === rowKey;
                      const valInfo = formatFeatureValue(feature.value);

                      return (
                        <button
                          key={rowKey}
                          type="button"
                          aria-pressed={Boolean(isSelected)}
                          onClick={() => setSelectedKey(rowKey)}
                          className={`w-full text-left p-4 space-y-2.5 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#B7FF3C] ${
                            isSelected ? "bg-[#B7FF3C]/[0.08]" : "hover:bg-white/[0.03]"
                          }`}
                        >
                          <div className="flex items-start justify-between gap-3">
                            <div className="min-w-0">
                              <p className="font-mono text-sm font-semibold text-white truncate">
                                {feature.name}
                              </p>
                              <p className="font-mono text-[11px] text-[#A6AEA9]">
                                {getEnvironmentLabel(feature)} • {feature.type || "Unknown"}
                              </p>
                            </div>
                            <FeatureStatusBadge enabled={feature.enabled} />
                          </div>

                          {feature.description && feature.description.trim() && (
                            <p className="text-xs text-[#A6AEA9] line-clamp-2">
                              {feature.description}
                            </p>
                          )}

                          <div className="flex items-center justify-between gap-2 rounded-lg border border-white/8 bg-[#050606]/80 px-2.5 py-1.5 text-xs">
                            <span className="text-[#A6AEA9]">Value</span>
                            <code
                              className={`font-mono truncate ${
                                valInfo.isEmptyString ? "text-[#A6AEA9] italic" : "text-white"
                              }`}
                            >
                              {valInfo.preview}
                            </code>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </DepthCard>
              </div>

              {/* Feature Detail Inspector */}
              <aside className="xl:col-span-4" aria-label="Feature details">
                {selectedFeature && selectedFormattedValue ? (
                  <DepthCard className="p-5 sm:p-6 space-y-5 xl:sticky xl:top-24">
                    <div className="flex items-start justify-between gap-3 border-b border-white/10 pb-4">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded-md border border-[#B7FF3C]/30 bg-[#B7FF3C]/10 px-2 py-0.5 font-mono text-[11px] text-[#B7FF3C] uppercase">
                            {selectedFeature.source_mode}
                          </span>
                          <span className="rounded-md border border-white/10 bg-[#050606] px-2 py-0.5 font-mono text-[11px] text-[#A6AEA9]">
                            {selectedFeature.type || "Unknown type"}
                          </span>
                        </div>
                        <h2 className="font-mono text-lg font-bold text-white mt-2 break-all">
                          {selectedFeature.name}
                        </h2>
                      </div>
                      <FeatureStatusBadge enabled={selectedFeature.enabled} />
                    </div>

                    <div className="space-y-1.5">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-[#A6AEA9]">
                        Description
                      </h3>
                      <p className="text-sm text-white/90 leading-relaxed">
                        {selectedFeature.description && selectedFeature.description.trim()
                          ? selectedFeature.description
                          : "No description provided."}
                      </p>
                    </div>

                    <div className="space-y-2 rounded-xl border border-white/10 bg-[#050606]/75 p-4 text-xs">
                      <div className="flex items-center justify-between gap-3">
                        <span className="text-[#A6AEA9]">Enabled State</span>
                        <span className="font-mono text-white">
                          {selectedFeature.enabled === true
                            ? "true (Enabled)"
                            : selectedFeature.enabled === false
                            ? "false (Disabled)"
                            : "null (Unavailable)"}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <span className="text-[#A6AEA9]">Environment Name</span>
                        <span className="font-medium text-white">
                          {selectedFeature.environment_name || "—"}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <span className="text-[#A6AEA9]">Environment Key</span>
                        <span className="font-mono text-white truncate max-w-[190px]" title={selectedFeature.environment_key}>
                          {selectedFeature.environment_key || "—"}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <span className="text-[#A6AEA9]">Feature ID</span>
                        <span className="font-mono text-white">{selectedFeature.id}</span>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <span className="text-[#A6AEA9]">Project ID</span>
                        <span className="font-mono text-white">
                          {selectedFeature.project_id || "—"}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <span className="text-[#A6AEA9]">Feature State ID</span>
                        <span className="font-mono text-white">
                          {selectedFeature.feature_state_id || "—"}
                        </span>
                      </div>
                    </div>

                    <div className="space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-xs font-semibold uppercase tracking-wider text-[#A6AEA9]">
                          Feature Value
                        </h3>
                        <span className="rounded border border-white/10 bg-[#050606] px-2 py-0.5 font-mono text-[11px] text-[#B7FF3C]">
                          type: {selectedFormattedValue.kind}
                        </span>
                      </div>

                      {selectedFormattedValue.isMultiline ? (
                        <pre className="rounded-xl border border-white/10 bg-[#050606] p-3 text-xs font-mono text-white overflow-x-auto max-h-64 whitespace-pre-wrap break-words">
                          {selectedFormattedValue.full}
                        </pre>
                      ) : (
                        <div className="rounded-xl border border-white/10 bg-[#050606] px-3.5 py-2.5 font-mono text-xs text-white break-all">
                          {selectedFormattedValue.full}
                        </div>
                      )}
                    </div>

                    <div className="pt-3 border-t border-white/10 space-y-2">
                      <button
                        type="button"
                        disabled={!canProposeChange}
                        onClick={() => setProposalModalOpen(true)}
                        className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2.5 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] disabled:opacity-50 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
                      >
                        <Plus className="h-4 w-4" aria-hidden="true" />
                        Propose Change
                      </button>
                      <p className="text-[11px] text-[#A6AEA9] leading-relaxed">
                        {canProposeChange
                          ? "Creates a validated, human-reviewed change proposal without mutating Flagsmith."
                          : "Change proposals require Live mode and a valid Flagsmith environment key."}
                      </p>
                    </div>
                  </DepthCard>
                ) : null}
              </aside>
            </div>
          )}
        </div>
      )}
        </>
      )}

      <FeatureProposalModal
        isOpen={proposalModalOpen}
        feature={selectedFeature}
        modePreference={modePreference}
        effectiveMode={effectiveMode}
        onClose={() => setProposalModalOpen(false)}
        onCreated={handleProposalCreated}
      />
    </div>
  );
}
