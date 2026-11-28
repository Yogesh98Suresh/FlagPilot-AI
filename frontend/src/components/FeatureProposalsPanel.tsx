import { useEffect, useState } from "react";
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  Clock,
  FileText,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { ApiError, apiClient } from "../api/client";
import { DepthCard } from "./DepthCard";
import { LoadingSkeleton } from "./LoadingSkeleton";
import { RiskBadge } from "./TrustBadge";
import type { FeatureProposalResponse, FeatureProposalStatus } from "../types";
import { formatFeatureValue } from "../utils/featureValues";

type ProposalStatusFilter = "all" | "pending" | "approved" | "rejected";

interface FeatureProposalsPanelProps {
  proposals: FeatureProposalResponse[];
  pendingTotal: number;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  selectedProposalId: string | null;
  statusFilter: ProposalStatusFilter;
  successBanner: string | null;
  onDismissSuccess: () => void;
  onSelectProposal: (proposalId: string) => void;
  onChangeStatusFilter: (status: ProposalStatusFilter) => void;
  onRefresh: () => void;
  onProposalUpdated: (updated: FeatureProposalResponse) => void;
  onRefreshFeatureAndRepropose?: (proposal: FeatureProposalResponse) => void;
  canDecide?: boolean;
}

function ProposalStatusBadge({ status }: { status: FeatureProposalStatus }) {
  const styleMap: Record<FeatureProposalStatus, string> = {
    pending: "border-amber-400/35 bg-amber-400/12 text-amber-300",
    approved: "border-[#B7FF3C]/35 bg-[#B7FF3C]/12 text-[#B7FF3C]",
    rejected: "border-[#FF786E]/35 bg-[#FF786E]/12 text-[#FF786E]",
    executed: "border-[#B7FF3C]/45 bg-[#B7FF3C]/20 text-[#B7FF3C]",
    failed: "border-[#FF786E]/45 bg-[#FF786E]/20 text-[#FF786E]",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold capitalize ${styleMap[status]}`}
    >
      {status}
    </span>
  );
}

function formatEnabledLabel(val: boolean | null): string {
  if (val === true) return "true (Enabled)";
  if (val === false) return "false (Disabled)";
  return "null (Unavailable)";
}

export function FeatureProposalsPanel({
  proposals,
  pendingTotal,
  loading,
  refreshing,
  error,
  selectedProposalId,
  statusFilter,
  successBanner,
  onDismissSuccess,
  onSelectProposal,
  onChangeStatusFilter,
  onRefresh,
  onProposalUpdated,
  onRefreshFeatureAndRepropose,
  canDecide = true,
}: FeatureProposalsPanelProps) {
  const [decidedBy, setDecidedBy] = useState("operator");
  const [decisionNote, setDecisionNote] = useState("");
  const [pendingConfirm, setPendingConfirm] = useState<"approve" | "reject" | null>(null);
  const [submittingDecision, setSubmittingDecision] = useState(false);
  const [decisionError, setDecisionError] = useState<{
    message: string;
    isDrift: boolean;
    isConflict: boolean;
  } | null>(null);
  const [decisionSuccess, setDecisionSuccess] = useState<string | null>(null);

  const selectedProposal =
    proposals.find((p) => p.id === selectedProposalId) ?? proposals[0] ?? null;

  useEffect(() => {
    setPendingConfirm(null);
    setDecisionError(null);
    setDecisionSuccess(null);
  }, [selectedProposal?.id]);

  const handleConfirmDecision = async () => {
    if (!selectedProposal || !pendingConfirm) return;
    const cleanActor = decidedBy.trim() || "operator";
    setSubmittingDecision(true);
    setDecisionError(null);
    setDecisionSuccess(null);

    try {
      const updated = await apiClient.decideFeatureProposal(selectedProposal.id, {
        decision: pendingConfirm,
        decision_note: decisionNote.trim(),
        decided_by: cleanActor,
      });
      setPendingConfirm(null);
      setDecisionNote("");
      setDecisionSuccess(
        updated.status === "approved"
          ? "Proposal approved and recorded in the audit trail. Live Flagsmith remains unchanged."
          : "Proposal rejected and recorded in the audit trail."
      );
      onProposalUpdated(updated);
    } catch (err) {
      if (err instanceof ApiError) {
        setDecisionError({
          message: err.message,
          isDrift: err.code === "baseline_drift",
          isConflict: err.status === 409 && err.code !== "baseline_drift",
        });
      } else {
        setDecisionError({
          message: err instanceof Error ? err.message : "Failed to record proposal decision.",
          isDrift: false,
          isConflict: false,
        });
      }
    } finally {
      setSubmittingDecision(false);
    }
  };

  const currentVal = selectedProposal ? formatFeatureValue(selectedProposal.current_value) : null;
  const proposedVal = selectedProposal ? formatFeatureValue(selectedProposal.proposed_value) : null;
  const ai = selectedProposal?.ai_assessment ?? null;

  return (
    <div className="space-y-5">
      {/* Toolbar: Status Filters + Pending Count + Refresh */}
      <DepthCard className="p-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <div
              className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-white/10 bg-[#050606] p-1"
              role="group"
              aria-label="Filter proposals by status"
            >
              {(
                [
                  { id: "all", label: "All" },
                  { id: "pending", label: `Pending (${pendingTotal})` },
                  { id: "approved", label: "Approved" },
                  { id: "rejected", label: "Rejected" },
                ] as Array<{ id: ProposalStatusFilter; label: string }>
              ).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={statusFilter === item.id}
                  onClick={() => onChangeStatusFilter(item.id)}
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
          </div>

          <button
            type="button"
            disabled={loading || refreshing}
            onClick={onRefresh}
            className="inline-flex items-center gap-2 rounded-xl border border-white/12 bg-[#050606] px-3.5 py-2 text-xs font-semibold text-white hover:border-[#B7FF3C]/45 disabled:opacity-60 transition-colors cursor-pointer self-start sm:self-auto focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${loading || refreshing ? "animate-spin text-[#B7FF3C]" : ""}`}
              aria-hidden="true"
            />
            {refreshing ? "Refreshing..." : "Refresh Proposals"}
          </button>
        </div>
      </DepthCard>

      {successBanner && (
        <div
          role="status"
          className="rounded-xl border border-[#B7FF3C]/35 bg-[#B7FF3C]/10 px-4 py-3 text-xs text-[#B7FF3C] flex items-center justify-between gap-3"
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{successBanner}</span>
          </div>
          <button
            type="button"
            onClick={onDismissSuccess}
            className="text-xs underline cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
          >
            Dismiss
          </button>
        </div>
      )}

      {loading ? (
        <LoadingSkeleton rows={3} />
      ) : error ? (
        <DepthCard variant="coral" className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-1">
            <h3 className="font-display text-lg font-bold text-white">Unable to load change proposals</h3>
            <p className="text-xs text-[#FF786E]">{error}</p>
          </div>
          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </button>
        </DepthCard>
      ) : proposals.length === 0 ? (
        <DepthCard className="py-12 px-6 text-center space-y-2.5">
          <FileText className="h-8 w-8 text-[#A6AEA9] mx-auto" aria-hidden="true" />
          <h3 className="font-display text-lg font-semibold text-white">
            No {statusFilter === "all" ? "" : `${statusFilter} `}feature proposals
          </h3>
          <p className="text-xs text-[#A6AEA9] max-w-md mx-auto">
            Select any live feature in the Feature Catalogue view and click Propose Change to submit an audited change proposal.
          </p>
        </DepthCard>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
          {/* Proposal List (Desktop Table + Mobile Cards) */}
          <div className="xl:col-span-6">
            <DepthCard className="p-0 sm:p-0 overflow-hidden">
              <div className="hidden md:block overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead className="border-b border-white/10 bg-[#050606]/80 text-[#A6AEA9]">
                    <tr>
                      <th className="px-4 py-3 font-medium">Feature</th>
                      <th className="px-4 py-3 font-medium">Environment</th>
                      <th className="px-4 py-3 font-medium">Risk</th>
                      <th className="px-4 py-3 font-medium">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/8">
                    {proposals.map((p) => {
                      const isSelected = selectedProposal?.id === p.id;
                      return (
                        <tr
                          key={p.id}
                          onClick={() => onSelectProposal(p.id)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              onSelectProposal(p.id);
                            }
                          }}
                          tabIndex={0}
                          data-selected={isSelected ? "true" : "false"}
                          aria-label={`Inspect proposal ${p.id} for ${p.feature_name} in ${p.environment_name}`}
                          className={`cursor-pointer transition-colors focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#B7FF3C] ${
                            isSelected ? "bg-[#B7FF3C]/[0.08]" : "hover:bg-white/[0.03]"
                          }`}
                        >
                          <td className="px-4 py-3.5 align-top">
                            <div className="font-mono text-sm font-semibold text-white">
                              {p.feature_name}
                            </div>
                            <div className="font-mono text-[11px] text-[#A6AEA9] mt-0.5">
                              {p.id} • by {p.requested_by}
                            </div>
                          </td>
                          <td className="px-4 py-3.5 align-top whitespace-nowrap text-white">
                            {p.environment_name || p.environment_key}
                          </td>
                          <td className="px-4 py-3.5 align-top whitespace-nowrap">
                            <RiskBadge risk={p.risk_level} />
                          </td>
                          <td className="px-4 py-3.5 align-top whitespace-nowrap">
                            <ProposalStatusBadge status={p.status} />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div className="md:hidden divide-y divide-white/8">
                {proposals.map((p) => {
                  const isSelected = selectedProposal?.id === p.id;
                  return (
                    <button
                      key={p.id}
                      type="button"
                      aria-pressed={isSelected}
                      onClick={() => onSelectProposal(p.id)}
                      className={`w-full text-left p-4 space-y-2 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#B7FF3C] ${
                        isSelected ? "bg-[#B7FF3C]/[0.08]" : "hover:bg-white/[0.03]"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="font-mono text-sm font-semibold text-white truncate">
                            {p.feature_name}
                          </p>
                          <p className="font-mono text-[11px] text-[#A6AEA9]">
                            {p.environment_name || p.environment_key} • by {p.requested_by}
                          </p>
                        </div>
                        <ProposalStatusBadge status={p.status} />
                      </div>
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <RiskBadge risk={p.risk_level} />
                        <span className="font-mono text-[11px] text-[#A6AEA9]">
                          {new Date(p.created_at).toLocaleString()}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </DepthCard>
          </div>

          {/* Selected Proposal Details & Review Inspector */}
          <aside className="xl:col-span-6" aria-label="Proposal details">
            {selectedProposal && currentVal && proposedVal ? (
              <DepthCard className="p-5 sm:p-6 space-y-5">
                {/* Header */}
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/10 pb-4">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <ProposalStatusBadge status={selectedProposal.status} />
                      <RiskBadge risk={selectedProposal.risk_level} />
                      <span className="rounded-md border border-white/10 bg-[#050606] px-2 py-0.5 font-mono text-[11px] text-[#A6AEA9]">
                        Validation: {selectedProposal.validation_status}
                      </span>
                    </div>
                    <h2 className="font-mono text-lg font-bold text-white mt-2 break-all">
                      {selectedProposal.feature_name}
                    </h2>
                    <p className="font-mono text-xs text-[#A6AEA9] mt-0.5">
                      {selectedProposal.id} • {selectedProposal.environment_name} • Requested by{" "}
                      <span className="text-white">{selectedProposal.requested_by}</span>
                    </p>
                  </div>
                </div>

                {/* Safe-mode banner */}
                <div className="rounded-xl border border-white/10 bg-[#050606]/70 px-3.5 py-2.5 text-xs text-[#A6AEA9] flex items-start gap-2">
                  <ShieldCheck className="h-4 w-4 text-[#B7FF3C] shrink-0 mt-0.5" aria-hidden="true" />
                  <span>
                    Approving records human authorization in the audit trail only and does not modify live Flagsmith.
                  </span>
                </div>

                {/* Reason */}
                <div className="space-y-1">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[#A6AEA9]">
                    Requested Rationale
                  </h3>
                  <p className="text-sm text-white/90">{selectedProposal.reason}</p>
                </div>

                {/* Current vs Proposed Diff */}
                <div className="space-y-2.5 rounded-xl border border-white/10 bg-[#050606]/80 p-4 text-xs">
                  <h3 className="font-semibold text-white">Proposed Configuration Diff</h3>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                    <div className="rounded-lg border border-white/8 bg-[#0B0E0D] p-3 space-y-1">
                      <div className="text-[#A6AEA9]">Enabled State</div>
                      {selectedProposal.change_enabled ? (
                        <div className="font-mono space-y-0.5">
                          <div className="text-[#A6AEA9]">
                            Current: <span className="text-white">{formatEnabledLabel(selectedProposal.current_enabled)}</span>
                          </div>
                          <div className="text-[#B7FF3C]">
                            Proposed: {formatEnabledLabel(selectedProposal.proposed_enabled)}
                          </div>
                        </div>
                      ) : (
                        <div className="font-mono text-[#A6AEA9]">
                          Unchanged ({formatEnabledLabel(selectedProposal.current_enabled)})
                        </div>
                      )}
                    </div>

                    <div className="rounded-lg border border-white/8 bg-[#0B0E0D] p-3 space-y-1">
                      <div className="text-[#A6AEA9]">Feature Value</div>
                      {selectedProposal.change_value ? (
                        <div className="font-mono space-y-1">
                          <div className="text-[#A6AEA9] break-all">
                            Current ({currentVal.kind}): <span className="text-white">{currentVal.full}</span>
                          </div>
                          <div className="text-[#B7FF3C] break-all">
                            Proposed ({proposedVal.kind}): {proposedVal.full}
                          </div>
                        </div>
                      ) : (
                        <div className="font-mono text-[#A6AEA9] break-all">
                          Unchanged ({currentVal.preview})
                        </div>
                      )}
                    </div>
                  </div>
                </div>

                {/* Validation Messages & Deterministic Risk Factors */}
                {(selectedProposal.validation_messages.length > 0 ||
                  selectedProposal.risk_factors.length > 0) && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                    {selectedProposal.risk_factors.length > 0 && (
                      <div className="rounded-xl border border-white/10 bg-[#050606]/60 p-3.5 space-y-1.5">
                        <h3 className="font-semibold text-white">Deterministic Risk Factors</h3>
                        <ul className="list-disc pl-4 space-y-1 text-[#A6AEA9]">
                          {selectedProposal.risk_factors.map((rf, idx) => (
                            <li key={idx}>{rf}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {selectedProposal.validation_messages.length > 0 && (
                      <div className="rounded-xl border border-amber-400/25 bg-amber-400/5 p-3.5 space-y-1.5">
                        <h3 className="font-semibold text-amber-300">Validation Notices</h3>
                        <ul className="list-disc pl-4 space-y-1 text-[#A6AEA9]">
                          {selectedProposal.validation_messages.map((msg, idx) => (
                            <li key={idx}>{msg}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                )}

                {/* AI Assessment (Advisory Only) */}
                {ai && (
                  <div className="rounded-xl border border-[#B7FF3C]/25 bg-[#050606]/80 p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Bot className="h-4 w-4 text-[#B7FF3C]" aria-hidden="true" />
                        <h3 className="font-display text-sm font-semibold text-white">
                          AI Risk &amp; Impact Assessment (Advisory Only)
                        </h3>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded border border-white/15 bg-[#0B0E0D] px-2 py-0.5 font-mono text-[11px] text-[#A6AEA9]">
                          {ai.status === "generated"
                            ? `${ai.provider}/${ai.actual_model || ai.model}`
                            : "Deterministic Fallback"}
                        </span>
                        {ai.fallback_used && (
                          <span className="rounded border border-amber-400/35 bg-amber-400/10 px-2 py-0.5 font-mono text-[11px] text-amber-300">
                            {ai.status === "generated"
                              ? `Fallback (${ai.attempts_count || 1} tries)`
                              : ai.error_category || "Fallback"}
                          </span>
                        )}
                      </div>
                    </div>

                    <p className="text-xs font-medium text-white">{ai.executive_summary}</p>
                    <p className="text-xs text-[#A6AEA9] leading-relaxed">{ai.what_happened}</p>

                    {ai.implications && ai.implications.length > 0 && (
                      <div className="space-y-1 pt-2 border-t border-white/8 text-xs">
                        <h4 className="font-semibold text-white">Blast Radius &amp; Implications</h4>
                        <ul className="list-disc pl-4 space-y-0.5 text-[#A6AEA9]">
                          {ai.implications.map((imp, idx) => (
                            <li key={idx}>{imp}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {ai.recommended_next_steps && ai.recommended_next_steps.length > 0 && (
                      <div className="space-y-1 pt-2 border-t border-white/8 text-xs">
                        <h4 className="font-semibold text-[#B7FF3C]">Verification &amp; Rollback Plan</h4>
                        <ul className="list-disc pl-4 space-y-0.5 text-white/85">
                          {ai.recommended_next_steps.map((step, idx) => (
                            <li key={idx}>{step}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {ai.error_detail && (
                      <p className="font-mono text-[11px] text-[#A6AEA9]">Note: {ai.error_detail}</p>
                    )}
                  </div>
                )}

                {/* Decision Audit Details when already decided */}
                {selectedProposal.status !== "pending" ? (
                  <div className="rounded-xl border border-white/10 bg-[#050606] p-4 space-y-2 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-white flex items-center gap-1.5">
                        <Clock className="h-3.5 w-3.5 text-[#A6AEA9]" aria-hidden="true" />
                        Decision Recorded
                      </span>
                      <span className="font-mono text-[#A6AEA9]">
                        {selectedProposal.decided_at
                          ? new Date(selectedProposal.decided_at).toLocaleString()
                          : "Timestamp unavailable"}
                      </span>
                    </div>
                    <div className="text-[#A6AEA9]">
                      Reviewed by:{" "}
                      <span className="font-mono text-white">
                        {selectedProposal.decided_by || "operator"}
                      </span>
                    </div>
                    {selectedProposal.decision_note && (
                      <div className="text-[#A6AEA9]">
                        Note: <span className="text-white">{selectedProposal.decision_note}</span>
                      </div>
                    )}
                    {selectedProposal.execution_blocked_reason && (
                      <div className="mt-2 rounded-lg border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-amber-200 flex items-start gap-2">
                        <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
                        <span>{selectedProposal.execution_blocked_reason}</span>
                      </div>
                    )}
                  </div>
                ) : (
                  /* Human Review Controls for Pending Proposals */
                  <div className="rounded-xl border border-white/10 bg-[#050606] p-4 space-y-3">
                    <h3 className="font-display text-sm font-semibold text-white">Human Review</h3>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                      <div className="space-y-1">
                        <label htmlFor="proposal-decided-by" className="block text-[#A6AEA9]">
                          Reviewer
                        </label>
                        <input
                          id="proposal-decided-by"
                          type="text"
                          value={decidedBy}
                          onChange={(e) => setDecidedBy(e.target.value)}
                          className="w-full rounded-lg border border-white/12 bg-[#0B0E0D] px-3 py-1.5 text-white focus:border-[#B7FF3C] focus:outline-none"
                        />
                      </div>
                      <div className="sm:col-span-2 space-y-1">
                        <label htmlFor="proposal-decision-note" className="block text-[#A6AEA9]">
                          Decision Note (optional)
                        </label>
                        <input
                          id="proposal-decision-note"
                          type="text"
                          value={decisionNote}
                          onChange={(e) => setDecisionNote(e.target.value)}
                          placeholder="Audit rationale for approval or rejection..."
                          className="w-full rounded-lg border border-white/12 bg-[#0B0E0D] px-3 py-1.5 text-white placeholder:text-[#A6AEA9]/60 focus:border-[#B7FF3C] focus:outline-none"
                        />
                      </div>
                    </div>

                    {decisionError && (
                      <div
                        role="alert"
                        className="rounded-lg border border-[#FF786E]/40 bg-[#FF786E]/10 px-3.5 py-3 text-xs text-[#FF786E] space-y-2.5"
                      >
                        <div className="flex items-start gap-2">
                          <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
                          <div className="space-y-1">
                            {decisionError.isDrift && (
                              <p className="font-semibold text-white">
                                Baseline Drift Detected — Stale Proposal
                              </p>
                            )}
                            <p>{decisionError.message}</p>
                            {decisionError.isDrift && (
                              <p className="text-[11px] text-[#A6AEA9]">
                                Your reviewer note is preserved. Reject this stale proposal or refresh live feature state to create a new proposal while preserving audit history.
                              </p>
                            )}
                          </div>
                        </div>
                        {(decisionError.isDrift || decisionError.isConflict) && (
                          <div className="flex flex-wrap gap-2 pl-6">
                            {decisionError.isDrift && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setDecisionError(null);
                                    setPendingConfirm("reject");
                                  }}
                                  className="rounded-lg border border-[#FF786E]/45 bg-[#0B0E0D] px-2.5 py-1 text-[11px] font-semibold text-[#FF786E] hover:bg-[#FF786E]/15 cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
                                >
                                  Reject Stale Proposal
                                </button>
                                {onRefreshFeatureAndRepropose && selectedProposal && (
                                  <button
                                    type="button"
                                    onClick={() => onRefreshFeatureAndRepropose(selectedProposal)}
                                    className="rounded-lg bg-[#B7FF3C] px-2.5 py-1 text-[11px] font-semibold text-[#050606] hover:bg-[#8DDB27] cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
                                  >
                                    Refresh Feature &amp; Create New Proposal
                                  </button>
                                )}
                              </>
                            )}
                            <button
                              type="button"
                              onClick={onRefresh}
                              className="rounded-lg border border-white/15 bg-[#0B0E0D] px-2.5 py-1 text-[11px] font-medium text-white hover:border-[#B7FF3C]/40 cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
                            >
                              Refresh Proposal List
                            </button>
                          </div>
                        )}
                      </div>
                    )}

                    {decisionSuccess && (
                      <div
                        role="status"
                        className="rounded-lg border border-[#B7FF3C]/35 bg-[#B7FF3C]/10 px-3.5 py-2 text-xs text-[#B7FF3C]"
                      >
                        {decisionSuccess}
                      </div>
                    )}

                    {canDecide && pendingConfirm ? (
                      <div className="rounded-lg border border-amber-400/35 bg-amber-400/10 p-3 space-y-2.5 text-xs">
                        <p className="text-amber-200 font-medium">
                          {pendingConfirm === "approve"
                            ? "Confirm Approval: This records human sign-off only in FlagPilot's audit log and does NOT modify Flagsmith."
                            : "Confirm Rejection: This marks the proposal rejected in the audit log with no Flagsmith changes."}
                        </p>
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            disabled={submittingDecision}
                            onClick={handleConfirmDecision}
                            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 font-semibold cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] disabled:opacity-50 ${
                              pendingConfirm === "approve"
                                ? "bg-[#B7FF3C] text-[#050606] hover:bg-[#8DDB27]"
                                : "bg-[#FF786E] text-[#050606] hover:opacity-90"
                            }`}
                          >
                            {submittingDecision
                              ? "Saving Decision..."
                              : pendingConfirm === "approve"
                              ? "Confirm Approval"
                              : "Confirm Rejection"}
                          </button>
                          <button
                            type="button"
                            disabled={submittingDecision}
                            onClick={() => setPendingConfirm(null)}
                            className="rounded-lg border border-white/15 bg-[#0B0E0D] px-3 py-1.5 text-white hover:border-white/30 cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    ) : canDecide ? (
                      <div className="flex flex-wrap gap-3 pt-1">
                        <button
                          type="button"
                          onClick={() => {
                            setDecisionError(null);
                            setPendingConfirm("approve");
                          }}
                          className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
                        >
                          <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                          Approve Proposal
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setDecisionError(null);
                            setPendingConfirm("reject");
                          }}
                          className="inline-flex items-center gap-2 rounded-xl border border-[#FF786E]/40 bg-[#FF786E]/10 px-4 py-2 text-xs font-semibold text-[#FF786E] hover:bg-[#FF786E]/20 cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
                        >
                          <XCircle className="h-4 w-4" aria-hidden="true" />
                          Reject Proposal
                        </button>
                      </div>
                    ) : <p className="text-xs text-[#A6AEA9]">Only organization Owners and Admins can review proposals.</p>}
                  </div>
                )}
              </DepthCard>
            ) : null}
          </aside>
        </div>
      )}
    </div>
  );
}
