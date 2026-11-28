import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowRight, Clock, FileText, Flag, RefreshCw, Shield, ShieldAlert } from "lucide-react";
import { apiClient } from "../api/client";
import { DepthCard } from "../components/DepthCard";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import { RiskBadge, TrustBadge } from "../components/TrustBadge";
import type { AuditLogItem, HistoryItem } from "../types";

interface HistoryPageProps {
  onOpenInvestigation: (id: string) => void;
  onOpenProposal?: (proposalId: string) => void;
}

type AuditFilter =
  | "all"
  | "proposal_all"
  | "FEATURE_PROPOSAL_CREATED"
  | "FEATURE_PROPOSAL_APPROVED"
  | "FEATURE_PROPOSAL_REJECTED"
  | "investigations";

const PROPOSAL_EVENTS = new Set([
  "FEATURE_PROPOSAL_CREATED",
  "FEATURE_PROPOSAL_APPROVED",
  "FEATURE_PROPOSAL_REJECTED",
]);

function isProposalAuditEvent(log: AuditLogItem): boolean {
  return log.target_type === "feature_proposal" || PROPOSAL_EVENTS.has(log.event_type);
}

export function HistoryPage({ onOpenInvestigation, onOpenProposal }: HistoryPageProps) {
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [view, setView] = useState<"investigations" | "audit">("investigations");
  const [auditFilter, setAuditFilter] = useState<AuditFilter>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [h, a] = await Promise.all([apiClient.getHistory(50), apiClient.getAuditLogs(100)]);
      setHistory(h);
      setAuditLogs(a);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load history and audit trail.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const filteredAuditLogs = useMemo(() => {
    return auditLogs.filter((log) => {
      if (auditFilter === "all") return true;
      if (auditFilter === "proposal_all") return isProposalAuditEvent(log);
      if (auditFilter === "investigations") return !isProposalAuditEvent(log);
      return log.event_type === auditFilter;
    });
  }, [auditLogs, auditFilter]);

  const proposalAuditCount = useMemo(
    () => auditLogs.filter(isProposalAuditEvent).length,
    [auditLogs]
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-white tracking-[-0.025em]">
            Investigation History &amp; Audit Trail
          </h1>
          <p className="text-sm text-[#A6AEA9] mt-1">
            All persisted investigations, feature flag proposal events, and human approval records.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="rounded-xl border border-white/10 bg-[#0B0E0D] p-1 flex gap-1">
            <button
              type="button"
              onClick={() => setView("investigations")}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-medium cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                view === "investigations" ? "bg-[#B7FF3C] text-[#050606] font-semibold" : "text-[#A6AEA9]"
              }`}
            >
              Investigations ({history.length})
            </button>
            <button
              type="button"
              onClick={() => setView("audit")}
              className={`rounded-lg px-3.5 py-1.5 text-xs font-medium cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                view === "audit" ? "bg-[#B7FF3C] text-[#050606] font-semibold" : "text-[#A6AEA9]"
              }`}
            >
              Audit Logs ({auditLogs.length})
            </button>
          </div>
          <button
            type="button"
            onClick={loadData}
            className="rounded-xl border border-white/10 bg-[#111613] p-2 text-white hover:border-[#B7FF3C]/40 cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
            title="Refresh history"
            aria-label="Refresh history and audit trail"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin text-[#B7FF3C]" : ""}`} aria-hidden="true" />
          </button>
        </div>
      </div>

      {error && (
        <DepthCard variant="coral" className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-start gap-2.5 text-xs text-[#FF786E]">
            <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={loadData}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] cursor-pointer self-start sm:self-auto"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </button>
        </DepthCard>
      )}

      {loading ? (
        <LoadingSkeleton rows={4} />
      ) : view === "investigations" ? (
        history.length === 0 ? (
          <DepthCard className="py-10 text-center space-y-2">
            <Clock className="h-8 w-8 text-[#A6AEA9] mx-auto" aria-hidden="true" />
            <h3 className="font-display text-lg font-semibold text-white">No investigations recorded yet</h3>
            <p className="text-sm text-[#A6AEA9]">
              Run an experiment investigation to populate your persistent history.
            </p>
          </DepthCard>
        ) : (
          <div className="space-y-3">
            {history.map((item) => (
              <DepthCard key={item.id} interactive className="p-4 sm:p-5">
                <button
                  type="button"
                  onClick={() => onOpenInvestigation(item.id)}
                  className="w-full text-left flex flex-col md:flex-row md:items-center justify-between gap-4 cursor-pointer"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-display text-base font-semibold text-white">
                        {item.experiment_name}
                      </span>
                      <span className="rounded bg-white/10 px-2 py-0.5 font-mono text-[11px] text-[#A6AEA9]">
                        {item.source_mode}
                      </span>
                      {item.pending_approvals > 0 && (
                        <span className="rounded-full bg-[#FF786E]/15 border border-[#FF786E]/40 px-2 py-0.5 text-[11px] text-[#FF786E]">
                          {item.pending_approvals} pending approval
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-[#A6AEA9] font-mono">
                      {item.id} • {item.findings_count} findings • {Math.round(item.evidence_completeness_score * 100)}% evidence coverage •{" "}
                      {new Date(item.created_at).toLocaleString()}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <RiskBadge risk={item.risk_level} />
                    <TrustBadge verdict={item.trust_verdict} />
                  </div>
                </button>
              </DepthCard>
            ))}
          </div>
        )
      ) : (
        <div className="space-y-4">
          {/* Audit Category / Event Filters */}
          <DepthCard className="p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div
                className="flex flex-wrap gap-1.5"
                role="group"
                aria-label="Filter audit events"
              >
                {(
                  [
                    { id: "all", label: `All Events (${auditLogs.length})` },
                    { id: "proposal_all", label: `Proposal Events (${proposalAuditCount})` },
                    { id: "FEATURE_PROPOSAL_CREATED", label: "Proposal Created" },
                    { id: "FEATURE_PROPOSAL_APPROVED", label: "Proposal Approved" },
                    { id: "FEATURE_PROPOSAL_REJECTED", label: "Proposal Rejected" },
                    { id: "investigations", label: "Investigations & Approvals" },
                  ] as Array<{ id: AuditFilter; label: string }>
                ).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    aria-pressed={auditFilter === item.id}
                    onClick={() => setAuditFilter(item.id)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                      auditFilter === item.id
                        ? "bg-[#B7FF3C] text-[#050606] font-semibold"
                        : "bg-[#050606] text-[#A6AEA9] border border-white/10 hover:text-white"
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>
          </DepthCard>

          {filteredAuditLogs.length === 0 ? (
            <DepthCard className="py-10 text-center space-y-2">
              <FileText className="h-8 w-8 text-[#A6AEA9] mx-auto mb-2" aria-hidden="true" />
              <p className="text-sm text-[#A6AEA9]">No audit events matched the selected filter.</p>
              {auditFilter !== "all" && (
                <button
                  type="button"
                  onClick={() => setAuditFilter("all")}
                  className="inline-flex items-center rounded-xl bg-[#B7FF3C] px-4 py-1.5 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] cursor-pointer"
                >
                  Show all events
                </button>
              )}
            </DepthCard>
          ) : (
            <div className="space-y-3">
              {filteredAuditLogs.map((log) => {
                const isProposal = isProposalAuditEvent(log);
                const proposalId = String(log.details_json?.proposal_id || log.target_id);
                const featureName = log.details_json?.feature_name
                  ? String(log.details_json.feature_name)
                  : null;
                const envName = log.details_json?.environment_name
                  ? String(log.details_json.environment_name)
                  : null;

                return (
                  <DepthCard key={log.id} className="p-4 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        {isProposal ? (
                          <Flag className="h-4 w-4 text-[#B7FF3C]" aria-hidden="true" />
                        ) : (
                          <Shield className="h-4 w-4 text-[#B7FF3C]" aria-hidden="true" />
                        )}
                        <span
                          className={`rounded-md border px-2 py-0.5 font-mono text-[11px] ${
                            isProposal
                              ? "border-[#B7FF3C]/35 bg-[#B7FF3C]/10 text-[#B7FF3C]"
                              : "border-white/15 bg-white/5 text-[#A6AEA9]"
                          }`}
                        >
                          {isProposal ? "Feature Proposal" : "Investigation / Lifecycle"}
                        </span>
                        <span className="font-mono font-semibold text-white">{log.event_type}</span>
                        <span className="text-[#A6AEA9]">
                          Actor: <span className="text-white">{log.actor}</span>
                        </span>
                      </div>
                      <span className="font-mono text-[#A6AEA9]">
                        {new Date(log.created_at).toLocaleString()}
                      </span>
                    </div>

                    {isProposal && (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/10 bg-[#050606]/80 px-3 py-2 text-xs">
                        <div className="flex flex-wrap items-center gap-2 text-[#A6AEA9]">
                          <span>
                            Proposal ID: <span className="font-mono text-white">{proposalId}</span>
                          </span>
                          {featureName && (
                            <span>
                              • Feature: <span className="font-mono text-white">{featureName}</span>
                            </span>
                          )}
                          {envName && (
                            <span>
                              • Environment: <span className="text-white">{envName}</span>
                            </span>
                          )}
                        </div>
                        {onOpenProposal && (
                          <button
                            type="button"
                            onClick={() => onOpenProposal(proposalId)}
                            className="inline-flex items-center gap-1 text-xs font-semibold text-[#B7FF3C] hover:underline cursor-pointer"
                          >
                            Inspect Proposal
                            <ArrowRight className="h-3 w-3" aria-hidden="true" />
                          </button>
                        )}
                      </div>
                    )}

                    <pre className="rounded-lg border border-white/10 bg-[#050606] p-2.5 text-xs font-mono text-[#A6AEA9] overflow-x-auto">
                      {JSON.stringify(log.details_json, null, 2)}
                    </pre>
                  </DepthCard>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
