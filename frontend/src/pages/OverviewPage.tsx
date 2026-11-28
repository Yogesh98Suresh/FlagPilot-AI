import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileText,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { apiClient } from "../api/client";
import { AnimatedNumber, DepthCard } from "../components/DepthCard";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { PixelInvestigationMotif, PixelStatusMatrix } from "../components/PixelMotifs";
import type { NavTab } from "../components/TopNav";
import { RiskBadge, SeverityPill, TrustBadge } from "../components/TrustBadge";
import type {
  AuditLogItem,
  FeatureProposalAnalyticsResponse,
  OverviewResponse,
  RiskLevel,
} from "../types";

interface OverviewPageProps {
  overview: OverviewResponse | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onNavigate: (tab: NavTab) => void;
  onOpenInvestigation: (id: string) => void;
  onOpenProposal?: (proposalId: string) => void;
}

const RISK_LEVELS: RiskLevel[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL", "UNKNOWN"];

const PROPOSAL_ACTIVITY_EVENTS = new Set([
  "FEATURE_PROPOSAL_CREATED",
  "FEATURE_PROPOSAL_APPROVED",
  "FEATURE_PROPOSAL_REJECTED",
]);

function formatProposalEventLabel(eventType: string): { label: string; style: string } {
  if (eventType === "FEATURE_PROPOSAL_APPROVED") {
    return {
      label: "APPROVED",
      style: "border-[#B7FF3C]/35 bg-[#B7FF3C]/12 text-[#B7FF3C]",
    };
  }
  if (eventType === "FEATURE_PROPOSAL_REJECTED") {
    return {
      label: "REJECTED",
      style: "border-[#FF786E]/35 bg-[#FF786E]/12 text-[#FF786E]",
    };
  }
  return {
    label: "CREATED",
    style: "border-amber-400/35 bg-amber-400/12 text-amber-300",
  };
}

export function OverviewPage({
  overview,
  loading,
  error,
  onRefresh,
  onNavigate,
  onOpenInvestigation,
  onOpenProposal,
}: OverviewPageProps) {
  const [analytics, setAnalytics] = useState<FeatureProposalAnalyticsResponse | null>(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(true);
  const [analyticsError, setAnalyticsError] = useState<string | null>(null);

  const [proposalActivity, setProposalActivity] = useState<AuditLogItem[]>([]);
  const [activityLoading, setActivityLoading] = useState(true);
  const [activityError, setActivityError] = useState<string | null>(null);

  const loadProposalSignals = useCallback(async () => {
    setAnalyticsLoading(true);
    setActivityLoading(true);
    setAnalyticsError(null);
    setActivityError(null);

    const [analyticsRes, auditRes] = await Promise.allSettled([
      apiClient.getFeatureProposalAnalytics(),
      apiClient.getAuditLogs(15, { targetType: "feature_proposal" }),
    ]);

    if (analyticsRes.status === "fulfilled") {
      setAnalytics(analyticsRes.value);
    } else {
      setAnalytics(null);
      setAnalyticsError(
        analyticsRes.reason instanceof Error
          ? analyticsRes.reason.message
          : "Unable to load feature proposal metrics."
      );
    }
    setAnalyticsLoading(false);

    if (auditRes.status === "fulfilled") {
      const filtered = (auditRes.value || []).filter((item) =>
        PROPOSAL_ACTIVITY_EVENTS.has(item.event_type)
      );
      setProposalActivity(filtered);
    } else {
      setProposalActivity([]);
      setActivityError(
        auditRes.reason instanceof Error
          ? auditRes.reason.message
          : "Unable to load recent proposal activity."
      );
    }
    setActivityLoading(false);
  }, []);

  useEffect(() => {
    loadProposalSignals();
  }, [loadProposalSignals]);

  const handleRefreshAll = () => {
    onRefresh();
    loadProposalSignals();
  };

  if (loading && !overview && analyticsLoading && !analytics) {
    return <LoadingSkeleton rows={4} />;
  }

  // Both overview and proposal analytics failed -> fail clearly, never show misleading zeros
  if (!overview && error && !analytics && analyticsError) {
    return (
      <DepthCard variant="coral" className="p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <h2 className="font-display text-xl font-bold text-white">
              Unable to load dashboard intelligence
            </h2>
            <p className="text-sm text-[#FF786E]">Overview API: {error}</p>
            <p className="text-sm text-[#FF786E]">Proposal Analytics API: {analyticsError}</p>
          </div>
          <button
            type="button"
            onClick={handleRefreshAll}
            className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2.5 text-sm font-semibold text-[#050606] hover:bg-[#8DDB27] transition-colors cursor-pointer shrink-0"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Retry
          </button>
        </div>
      </DepthCard>
    );
  }

  const conn = overview?.connection_status ?? null;
  const trustTotal = overview
    ? Object.values(overview.trust_distribution).reduce((a, b) => a + b, 0)
    : 0;
  const riskTotal = overview
    ? Object.values(overview.risk_distribution).reduce((a, b) => a + b, 0)
    : 0;

  const invPending = overview ? overview.pending_approvals_count : null;
  const propPending = analytics ? (analytics.by_status?.pending ?? 0) : null;
  const unifiedPendingTotal =
    invPending !== null || propPending !== null ? (invPending ?? 0) + (propPending ?? 0) : null;

  const partialWarnings: string[] = [];
  if (error && !overview) partialWarnings.push(`Investigation overview unavailable: ${error}`);
  if (analyticsError && !analytics) partialWarnings.push(`Proposal metrics unavailable: ${analyticsError}`);
  if (activityError) partialWarnings.push(`Proposal activity unavailable: ${activityError}`);

  const anyRefreshing = loading || analyticsLoading || activityLoading;

  return (
    <div className="space-y-6">
      {partialWarnings.length > 0 && (
        <div
          role="alert"
          className="rounded-xl border border-amber-400/35 bg-amber-400/10 px-4 py-3 text-xs text-amber-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="h-4 w-4 text-amber-300 shrink-0 mt-0.5" aria-hidden="true" />
            <div className="space-y-0.5">
              <p className="font-semibold text-white">Partial Dashboard Data</p>
              <p>{partialWarnings.join(" • ")}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleRefreshAll}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/40 bg-[#050606] px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-400/15 cursor-pointer self-start sm:self-auto"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </button>
        </div>
      )}

      {/* Hero Banner */}
      <DepthCard
        variant={conn ? (conn.connected ? "lime" : "coral") : "default"}
        className="overflow-hidden p-6 sm:p-8"
      >
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-6">
          <div className="space-y-3.5 max-w-3xl">
            <div className="inline-flex items-center gap-2.5 rounded-full border border-white/10 bg-[#050606]/75 px-3.5 py-1.5 text-xs font-medium text-[#A6AEA9]">
              <PixelStatusMatrix tone={conn?.connected ? "lime" : "coral"} />
              <span>
                {!conn
                  ? "Flagsmith Status Unavailable (Proposal Store Online)"
                  : conn.mode === "demo"
                  ? "Demo Sandbox Active (Simulated Flagsmith Payloads)"
                  : conn.connected
                  ? "Live Flagsmith Management API Connected"
                  : "Flagsmith Live Credentials Not Configured"}
              </span>
            </div>
            <h1 className="font-display text-4xl sm:text-5xl xl:text-[3.35rem] font-bold text-white leading-[1.06] tracking-[-0.03em]">
              Don't just find the winner.{" "}
              <span className="text-[#B7FF3C]">Verify the experiment.</span>
            </h1>
            <p className="text-sm sm:text-base text-[#A6AEA9] leading-relaxed max-w-2xl">
              FlagPilot AI inspects Flagsmith experiments, multivariate weights, exposure skew, silent metrics,
              and audited feature change proposals before you ship.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={() => onNavigate("experiments")}
              className="inline-flex items-center gap-2.5 rounded-xl bg-[#B7FF3C] px-6 py-3.5 text-sm sm:text-base font-bold text-[#050606] shadow-[0_0_32px_-6px_rgba(183,255,60,0.85)] hover:bg-[#8DDB27] transition-all cursor-pointer"
            >
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              Investigate an Experiment
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={handleRefreshAll}
              className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-[#050606]/70 px-4 py-3.5 text-sm font-semibold text-white hover:border-[#B7FF3C]/40 transition-colors cursor-pointer"
            >
              <RefreshCw
                className={`h-4 w-4 ${anyRefreshing ? "animate-spin text-[#B7FF3C]" : ""}`}
                aria-hidden="true"
              />
              Refresh
            </button>
          </div>
        </div>
      </DepthCard>

      {/* Top KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
        <DepthCard interactive delay={0.04}>
          <div className="flex items-center justify-between text-xs font-medium text-[#A6AEA9]">
            <span>Flagsmith Experiments</span>
            <PixelInvestigationMotif />
          </div>
          <div className="mt-3 font-display text-4xl sm:text-5xl font-bold text-white tracking-tight">
            {overview ? <AnimatedNumber value={overview.experiments_count} /> : "—"}
          </div>
          <p className="mt-2 text-xs text-[#A6AEA9]">
            {!overview
              ? "Overview API unavailable"
              : conn?.mode === "demo"
              ? "Demo sandbox scenarios"
              : "Discovered in active workspace"}
          </p>
        </DepthCard>

        <DepthCard interactive delay={0.08}>
          <div className="flex items-center justify-between text-xs font-medium text-[#A6AEA9]">
            <span>Investigations Run</span>
            <CheckCircle2 className="h-4 w-4 text-[#B7FF3C]" aria-hidden="true" />
          </div>
          <div className="mt-3 font-display text-4xl sm:text-5xl font-bold text-[#B7FF3C] tracking-tight">
            {overview ? <AnimatedNumber value={overview.investigations_count} /> : "—"}
          </div>
          <p className="mt-2 text-xs text-[#A6AEA9]">
            {overview ? "Persisted in SQLite audit store" : "Overview API unavailable"}
          </p>
        </DepthCard>

        <DepthCard
          interactive
          delay={0.12}
          variant={(unifiedPendingTotal ?? 0) > 0 ? "coral" : "default"}
        >
          <div className="flex items-center justify-between text-xs font-medium text-[#A6AEA9]">
            <span>Pending Human Approvals</span>
            <ShieldAlert
              className={`h-4 w-4 ${(unifiedPendingTotal ?? 0) > 0 ? "text-[#FF786E]" : "text-[#A6AEA9]"}`}
              aria-hidden="true"
            />
          </div>
          <div
            className={`mt-3 font-display text-4xl sm:text-5xl font-bold tracking-tight ${
              (unifiedPendingTotal ?? 0) > 0 ? "text-[#FF786E]" : "text-white"
            }`}
          >
            {unifiedPendingTotal !== null ? <AnimatedNumber value={unifiedPendingTotal} /> : "—"}
          </div>
          <p className="mt-2 text-xs text-[#A6AEA9]">
            {invPending !== null && propPending !== null
              ? `${invPending} investigation • ${propPending} feature proposal`
              : invPending !== null
              ? `${invPending} investigation (proposal total unavailable)`
              : propPending !== null
              ? `${propPending} feature proposal (overview unavailable)`
              : "Approval counts unavailable"}
          </p>
        </DepthCard>

        <DepthCard interactive delay={0.16}>
          <div className="flex items-center justify-between text-xs font-medium text-[#A6AEA9]">
            <span>Audit Trail Records</span>
            <Clock className="h-4 w-4 text-[#A6AEA9]" aria-hidden="true" />
          </div>
          <div className="mt-3 font-display text-4xl sm:text-5xl font-bold text-white tracking-tight">
            {overview ? <AnimatedNumber value={overview.audit_events_count} /> : "—"}
          </div>
          <p className="mt-2 text-xs text-[#A6AEA9]">
            {overview ? "Immutable decision & proposal log" : "Overview API unavailable"}
          </p>
        </DepthCard>
      </div>

      {/* Proposal Intelligence & Recent Proposal Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <DepthCard className="lg:col-span-6 space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="font-display text-xl font-bold text-white">
                Feature Proposal Analytics
              </h2>
              <p className="text-xs text-[#A6AEA9]">
                Lifecycle breakdown and deterministic risk profile
              </p>
            </div>
            {analytics && (
              <span className="rounded-md border border-[#B7FF3C]/30 bg-[#B7FF3C]/10 px-2.5 py-0.5 font-mono text-[11px] text-[#B7FF3C]">
                {analytics.scope === "full_dataset" ? "Full Dataset" : "Paginated Sample"}
              </span>
            )}
          </div>

          {analyticsError && !analytics ? (
            <div className="rounded-xl border border-[#FF786E]/35 bg-[#FF786E]/10 p-4 text-xs text-[#FF786E] flex items-center justify-between gap-3">
              <span>{analyticsError}</span>
              <button
                type="button"
                onClick={loadProposalSignals}
                className="rounded-lg bg-[#B7FF3C] px-3 py-1.5 font-semibold text-[#050606] hover:bg-[#8DDB27] cursor-pointer shrink-0"
              >
                Retry
              </button>
            </div>
          ) : analytics ? (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                <div className="rounded-xl border border-white/10 bg-[#050606]/70 p-3">
                  <span className="text-[#A6AEA9]">Total</span>
                  <div className="mt-1 font-display text-2xl font-bold text-white tabular-nums">
                    {analytics.total}
                  </div>
                </div>
                <div className="rounded-xl border border-white/10 bg-[#050606]/70 p-3">
                  <span className="text-[#A6AEA9]">Pending</span>
                  <div className="mt-1 font-display text-2xl font-bold text-amber-300 tabular-nums">
                    {analytics.by_status.pending ?? 0}
                  </div>
                </div>
                <div className="rounded-xl border border-white/10 bg-[#050606]/70 p-3">
                  <span className="text-[#A6AEA9]">Approved</span>
                  <div className="mt-1 font-display text-2xl font-bold text-[#B7FF3C] tabular-nums">
                    {analytics.by_status.approved ?? 0}
                  </div>
                </div>
                <div className="rounded-xl border border-white/10 bg-[#050606]/70 p-3">
                  <span className="text-[#A6AEA9]">Rejected</span>
                  <div className="mt-1 font-display text-2xl font-bold text-[#FF786E] tabular-nums">
                    {analytics.by_status.rejected ?? 0}
                  </div>
                </div>
              </div>

              <div className="pt-3 border-t border-white/10 space-y-2.5">
                <h3 className="font-display text-sm font-semibold text-white">
                  Proposal Risk Distribution
                </h3>
                <div className="flex flex-wrap gap-2">
                  {RISK_LEVELS.map((level) => (
                    <div
                      key={level}
                      className="rounded-xl border border-white/10 bg-[#050606]/75 px-3 py-2 text-xs flex items-center gap-2"
                    >
                      <span className="font-semibold text-white">{level}</span>
                      <span className="font-mono text-[#B7FF3C] tabular-nums">
                        {analytics.by_risk[level] ?? 0}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <p className="text-[11px] text-[#A6AEA9]">{analytics.scope_note}</p>
            </>
          ) : null}
        </DepthCard>

        <DepthCard className="lg:col-span-6 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="font-display text-xl font-bold text-white">
                Recent Proposal Activity
              </h2>
              <p className="text-xs text-[#A6AEA9]">
                Persisted proposal creation, approval, and rejection events
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("history")}
              className="text-xs font-medium text-[#B7FF3C] hover:underline cursor-pointer"
            >
              View audit log →
            </button>
          </div>

          {activityError ? (
            <div className="rounded-xl border border-[#FF786E]/35 bg-[#FF786E]/10 p-4 text-xs text-[#FF786E] flex items-center justify-between gap-3">
              <span>{activityError}</span>
              <button
                type="button"
                onClick={loadProposalSignals}
                className="rounded-lg bg-[#B7FF3C] px-3 py-1.5 font-semibold text-[#050606] hover:bg-[#8DDB27] cursor-pointer shrink-0"
              >
                Retry
              </button>
            </div>
          ) : proposalActivity.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/15 bg-[#050606]/50 p-6 text-center space-y-2.5">
              <FileText className="h-6 w-6 text-[#A6AEA9] mx-auto" aria-hidden="true" />
              <p className="text-sm text-[#A6AEA9]">
                No feature proposal activity recorded yet.
              </p>
              <button
                type="button"
                onClick={() => onNavigate("features")}
                className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] cursor-pointer"
              >
                Open Feature Catalogue
              </button>
            </div>
          ) : (
            <div className="space-y-2.5 max-h-[320px] overflow-y-auto pr-1">
              {proposalActivity.slice(0, 8).map((log) => {
                const badge = formatProposalEventLabel(log.event_type);
                const proposalId = String(log.details_json?.proposal_id || log.target_id);
                const featureName = log.details_json?.feature_name
                  ? String(log.details_json.feature_name)
                  : null;
                const envName = log.details_json?.environment_name
                  ? String(log.details_json.environment_name)
                  : null;

                return (
                  <button
                    key={log.id}
                    type="button"
                    onClick={() =>
                      onOpenProposal ? onOpenProposal(proposalId) : onNavigate("features")
                    }
                    className="w-full text-left rounded-xl border border-white/10 bg-[#050606]/70 p-3 hover:border-[#B7FF3C]/40 transition-colors flex flex-col sm:flex-row sm:items-center justify-between gap-2 cursor-pointer"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`rounded-md border px-2 py-0.5 font-mono text-[11px] font-semibold ${badge.style}`}
                        >
                          {log.event_type}
                        </span>
                        <span className="font-mono text-xs text-white truncate">{proposalId}</span>
                      </div>
                      <p className="text-xs text-[#A6AEA9] truncate">
                        Actor: <span className="text-white">{log.actor}</span>
                        {featureName ? ` • ${featureName}` : ""}
                        {envName ? ` (${envName})` : ""}
                      </p>
                    </div>
                    <span className="font-mono text-[11px] text-[#A6AEA9] shrink-0">
                      {new Date(log.created_at).toLocaleString()}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </DepthCard>
      </div>

      {/* Distributions + Recent Investigations */}
      {overview && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Trust & Risk Distribution */}
          <DepthCard className="lg:col-span-5 space-y-6">
            <div>
              <h2 className="font-display text-xl font-bold text-white">Trustworthiness Distribution</h2>
              <p className="text-xs text-[#A6AEA9]">Computed from persisted investigations</p>
              {trustTotal === 0 ? (
                <p className="mt-4 rounded-xl border border-white/10 bg-[#050606]/60 p-4 text-sm text-[#A6AEA9]">
                  No investigations have been run yet. Open Experiments to analyze your first experiment.
                </p>
              ) : (
                <div className="mt-4 space-y-3">
                  {Object.entries(overview.trust_distribution).map(([verdict, count]) => {
                    const pct = Math.round((count / trustTotal) * 100);
                    const barColor =
                      verdict === "TRUSTWORTHY"
                        ? "bg-[#B7FF3C]"
                        : verdict === "UNRELIABLE"
                        ? "bg-[#FF786E]"
                        : verdict === "CAUTION"
                        ? "bg-amber-400"
                        : "bg-white/40";
                    return (
                      <div key={verdict} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <span className="text-white font-medium">{verdict.replace("_", " ")}</span>
                          <span className="font-mono text-[#A6AEA9]">
                            {count} ({pct}%)
                          </span>
                        </div>
                        <div className="h-2.5 rounded-full bg-[#050606] overflow-hidden border border-white/5">
                          <div className={`h-full rounded-full ${barColor}`} style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="pt-4 border-t border-white/10">
              <h3 className="font-display text-base font-semibold text-white">Investigation Risk Breakdown</h3>
              {riskTotal === 0 ? (
                <p className="mt-2 text-xs text-[#A6AEA9]">Waiting for investigation telemetry.</p>
              ) : (
                <div className="mt-3 flex flex-wrap gap-2">
                  {Object.entries(overview.risk_distribution).map(([risk, count]) => (
                    <div
                      key={risk}
                      className="rounded-xl border border-white/10 bg-[#050606]/70 px-3 py-2 text-xs flex items-center gap-2"
                    >
                      <span className="font-semibold text-white">{risk}</span>
                      <span className="font-mono text-[#B7FF3C]">{count}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </DepthCard>

          {/* Top Findings & Recent Investigations */}
          <DepthCard className="lg:col-span-7 space-y-6">
            <div>
              <div className="flex items-center justify-between mb-3">
                <div>
                  <h2 className="font-display text-xl font-bold text-white">Recent Investigations</h2>
                  <p className="text-xs text-[#A6AEA9]">Click any report to inspect evidence and approvals</p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate("history")}
                  className="text-xs font-medium text-[#B7FF3C] hover:underline cursor-pointer"
                >
                  View all history →
                </button>
              </div>

              {overview.recent_investigations.length === 0 ? (
                <div className="rounded-xl border border-dashed border-white/15 bg-[#050606]/50 p-6 text-center space-y-3">
                  <p className="text-sm text-[#A6AEA9]">
                    No completed investigations yet. Start one from the Experiments catalog.
                  </p>
                  <button
                    type="button"
                    onClick={() => onNavigate("experiments")}
                    className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27]"
                  >
                    Browse Experiments
                  </button>
                </div>
              ) : (
                <div className="space-y-2.5">
                  {overview.recent_investigations.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => onOpenInvestigation(item.id)}
                      className="w-full text-left rounded-xl border border-white/10 bg-[#050606]/70 p-3.5 hover:border-[#B7FF3C]/40 transition-all flex flex-col sm:flex-row sm:items-center justify-between gap-2 cursor-pointer"
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-sm text-white">{item.experiment_name}</span>
                          <span className="rounded bg-white/5 px-1.5 py-0.5 font-mono text-[11px] text-[#A6AEA9]">
                            {item.source_mode}
                          </span>
                        </div>
                        <p className="text-xs text-[#A6AEA9] mt-0.5">
                          {item.findings_count} finding(s) • {new Date(item.created_at).toLocaleString()}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <RiskBadge risk={item.risk_level} />
                        <TrustBadge verdict={item.trust_verdict} />
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>

            {overview.top_findings.length > 0 && (
              <div className="pt-4 border-t border-white/10">
                <h3 className="font-display text-base font-semibold text-white mb-3 flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-[#FF786E]" aria-hidden="true" />
                  Important Findings Highlighted
                </h3>
                <div className="space-y-2">
                  {overview.top_findings.map((f, idx) => (
                    <button
                      key={`${f.investigation_id}-${idx}`}
                      type="button"
                      onClick={() => onOpenInvestigation(f.investigation_id)}
                      className="w-full text-left rounded-xl border border-white/8 bg-[#050606]/50 px-3.5 py-2.5 hover:border-white/25 transition-colors flex items-center justify-between gap-3 cursor-pointer"
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-white truncate">{f.title}</p>
                        <p className="text-xs text-[#A6AEA9] truncate">{f.experiment_name}</p>
                      </div>
                      <SeverityPill severity={f.severity} />
                    </button>
                  ))}
                </div>
              </div>
            )}
          </DepthCard>
        </div>
      )}
    </div>
  );
}
