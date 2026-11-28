import { useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Database,
  FileSearch,
  GitCommitHorizontal,
  HelpCircle,
  Play,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { apiClient } from "../api/client";
import { DepthCard, AnimatedNumber } from "../components/DepthCard";
import { EvidenceChart } from "../components/EvidenceChart";
import { PixelStatusMatrix } from "../components/PixelMotifs";
import { EpistemicPill, RiskBadge, SeverityPill, TrustBadge } from "../components/TrustBadge";
import type { ExperimentSummary, InvestigationResponse, ModePreference } from "../types";

interface InvestigationWorkspacePageProps {
  investigation: InvestigationResponse | null;
  experiments: ExperimentSummary[];
  modePreference: ModePreference;
  loading: boolean;
  onRunInvestigation: (experimentId: string, envKey?: string) => void;
  onInvestigationUpdated: (updated: InvestigationResponse) => void;
  canDecide?: boolean;
}

type WorkspaceSubTab = "overview" | "evidence" | "approvals";

export function InvestigationWorkspacePage({
  investigation,
  experiments,
  modePreference,
  loading,
  onRunInvestigation,
  onInvestigationUpdated,
  canDecide = true,
}: InvestigationWorkspacePageProps) {
  const [subTab, setSubTab] = useState<WorkspaceSubTab>("overview");
  const [selectedExpId, setSelectedExpId] = useState<string>(
    investigation?.experiment_id || experiments[0]?.id || "exp-demo-srm-checkout"
  );
  const [decisionNote, setDecisionNote] = useState("");
  const [operatorName, setOperatorName] = useState("engineer@team");
  const [approvalBusyId, setApprovalBusyId] = useState<string | null>(null);
  const [approvalFeedback, setApprovalFeedback] = useState<string | null>(null);
  const [evidenceFilter, setEvidenceFilter] = useState<string>("all");

  const handleLaunch = () => {
    const exp = experiments.find((e) => e.id === selectedExpId);
    onRunInvestigation(selectedExpId, exp?.environment_key);
  };

  const handleApproval = async (approvalId: string, decision: "approve" | "reject") => {
    if (!investigation) return;
    setApprovalBusyId(approvalId);
    setApprovalFeedback(null);
    try {
      const res = await apiClient.decideApproval(
        investigation.id,
        approvalId,
        decision,
        decisionNote,
        operatorName
      );
      setApprovalFeedback(res.message);
      const refreshed = await apiClient.getInvestigation(investigation.id);
      onInvestigationUpdated(refreshed);
      setDecisionNote("");
    } catch (err) {
      setApprovalFeedback(err instanceof Error ? err.message : "Approval request failed.");
    } finally {
      setApprovalBusyId(null);
    }
  };

  const filteredEvidence = (investigation?.evidence_catalog || []).filter((e) =>
    evidenceFilter === "all" ? true : e.source === evidenceFilter
  );
  const evidenceSources = Array.from(
    new Set((investigation?.evidence_catalog || []).map((e) => e.source))
  );

  return (
    <div className="space-y-6">
      {/* Top Investigation Launcher Bar */}
      <DepthCard className="p-4 sm:p-5">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <PixelStatusMatrix tone={loading ? "lime" : "muted"} pulse={loading} />
            <div>
              <h1 className="font-display text-2xl sm:text-3xl font-bold text-white tracking-[-0.02em]">
                Investigation Workspace
              </h1>
              <p className="text-xs text-[#A6AEA9]">
                Deterministic telemetry checks + Flagsmith audit correlation + grounded AI synthesis
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <select
              value={selectedExpId}
              onChange={(e) => setSelectedExpId(e.target.value)}
              className="rounded-xl border border-white/15 bg-[#050606] px-3.5 py-2.5 text-sm text-white focus:border-[#B7FF3C] focus:outline-none min-w-[240px]"
            >
              {experiments.length === 0 ? (
                <option value={selectedExpId}>{selectedExpId}</option>
              ) : (
                experiments.map((exp) => (
                  <option key={exp.id} value={exp.id}>
                    {exp.name} ({exp.source_mode})
                  </option>
                ))
              )}
            </select>

            <button
              type="button"
              disabled={loading || !selectedExpId}
              onClick={handleLaunch}
              className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2.5 text-sm font-semibold text-[#050606] hover:bg-[#8DDB27] disabled:opacity-60 transition-all cursor-pointer"
            >
              <Play className="h-4 w-4 fill-current" />
              {loading ? "Analyzing..." : `Run Investigation (${modePreference})`}
            </button>
          </div>
        </div>
      </DepthCard>

      {loading && (
        <DepthCard variant="lime">
          <div className="flex items-center gap-4">
            <PixelStatusMatrix tone="lime" pulse />
            <div>
              <p className="font-display text-base font-semibold text-white">
                Investigating Flagsmith experiment integrity...
              </p>
              <p className="text-xs text-[#A6AEA9] mt-0.5">
                Loading experiment context ({modePreference} mode), running Chi-square SRM & Wilson CIs, correlating audit logs, and synthesizing explanation.
              </p>
            </div>
          </div>
        </DepthCard>
      )}

      {!investigation && !loading ? (
        <DepthCard className="py-12 text-center space-y-3">
          <ShieldCheck className="h-10 w-10 text-[#B7FF3C] mx-auto" />
          <h2 className="font-display text-xl font-bold text-white">Select an experiment to investigate</h2>
          <p className="text-sm text-[#A6AEA9] max-w-lg mx-auto">
            Choose any Flagsmith experiment above and click Run Investigation to inspect traffic split integrity,
            sample power, silent metrics, config correlations, and evidence-backed next steps.
          </p>
        </DepthCard>
      ) : (
        investigation && (
          <>
            {/* Verdict Hero Card */}
            <DepthCard
              variant={
                investigation.trust_verdict === "UNRELIABLE"
                  ? "coral"
                  : investigation.trust_verdict === "TRUSTWORTHY"
                  ? "lime"
                  : "default"
              }
            >
              <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-6">
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <TrustBadge verdict={investigation.trust_verdict} />
                    <RiskBadge risk={investigation.risk_level} />
                    <span
                      className={`rounded-md border px-2.5 py-0.5 font-mono text-xs ${
                        investigation.source_mode === "demo"
                          ? "border-amber-400/35 bg-amber-400/10 text-amber-200"
                          : "border-[#B7FF3C]/35 bg-[#B7FF3C]/10 text-[#B7FF3C]"
                      }`}
                    >
                      {investigation.source_mode === "demo"
                        ? "DEMO FIXTURE (SIMULATED)"
                        : "LIVE FLAGSMITH API"}
                    </span>
                    <span className="font-mono text-xs text-[#A6AEA9]">ID: {investigation.id}</span>
                  </div>
                  <h2 className="font-display text-3xl sm:text-4xl xl:text-[2.5rem] font-bold text-white tracking-[-0.025em] leading-tight">
                    {investigation.experiment_name}
                  </h2>
                  <p className="text-sm sm:text-base text-white/90 max-w-3xl">{investigation.headline}</p>
                </div>

                <div className="grid grid-cols-3 gap-4 shrink-0 rounded-2xl border border-white/10 bg-[#050606]/75 p-5 shadow-inner">
                  <div
                    className="text-center px-3"
                    title={investigation.evidence_completeness_note}
                  >
                    <div className="text-xs font-medium text-[#A6AEA9]">Evidence Coverage</div>
                    <div className="font-display text-3xl sm:text-4xl font-bold text-[#B7FF3C] mt-1 tracking-tight">
                      <AnimatedNumber
                        value={Math.round(investigation.evidence_completeness_score * 100)}
                        suffix="%"
                      />
                    </div>
                  </div>
                  <div className="text-center px-3 border-x border-white/10">
                    <div className="text-xs font-medium text-[#A6AEA9]">Findings</div>
                    <div className="font-display text-3xl sm:text-4xl font-bold text-white mt-1 tracking-tight">
                      {investigation.findings.length}
                    </div>
                  </div>
                  <div className="text-center px-3">
                    <div className="text-xs font-medium text-[#A6AEA9]">Exposures</div>
                    <div className="font-display text-3xl sm:text-4xl font-bold text-white mt-1 tracking-tight">
                      {(investigation.statistical_summary.total_exposures ?? 0).toLocaleString()}
                    </div>
                  </div>
                </div>
              </div>

              {/* Investigation Steps Strip */}
              <div className="mt-6 pt-5 border-t border-white/10 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {investigation.steps.map((step) => (
                  <div
                    key={step.step_key}
                    className="rounded-xl border border-white/10 bg-[#050606]/60 px-3.5 py-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-white">{step.label}</span>
                      {step.status === "completed" ? (
                        <CheckCircle2 className="h-4 w-4 text-[#B7FF3C] shrink-0" />
                      ) : (
                        <AlertTriangle className="h-4 w-4 text-amber-300 shrink-0" />
                      )}
                    </div>
                    <p className="text-[11px] text-[#A6AEA9] mt-1">{step.detail}</p>
                  </div>
                ))}
              </div>
            </DepthCard>

            {/* Sub-Navigation: Findings & Charts | Evidence Explorer | Recommendations & Approvals */}
            <div className="flex flex-wrap items-center gap-2 border-b border-white/10 pb-3">
              {[
                { id: "overview", label: `Analysis & Findings (${investigation.findings.length})`, icon: ShieldCheck },
                { id: "evidence", label: `Evidence Explorer (${investigation.evidence_catalog.length})`, icon: FileSearch },
                { id: "approvals", label: `Recommendations & Approval (${investigation.recommendations.length})`, icon: CheckCircle2 },
              ].map((t) => {
                const Icon = t.icon;
                const active = subTab === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setSubTab(t.id as WorkspaceSubTab)}
                    className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-medium transition-all cursor-pointer ${
                      active
                        ? "bg-[#B7FF3C] text-[#050606] font-semibold"
                        : "bg-[#111613] text-[#A6AEA9] border border-white/10 hover:text-white"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {t.label}
                  </button>
                );
              })}
            </div>

            {subTab === "overview" && (
              <div className="space-y-6">
                {/* Traffic & Conversion Charts */}
                <EvidenceChart
                  variants={investigation.variants}
                  srmImbalanced={Boolean(investigation.statistical_summary.srm?.is_imbalanced)}
                  srmChi2={investigation.statistical_summary.srm?.chi2_statistic ?? null}
                  srmPDisplay={investigation.statistical_summary.srm?.p_value_display ?? null}
                />

                <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                  {/* Deterministic Findings */}
                  <div className="lg:col-span-7 space-y-4">
                    <h3 className="font-display text-xl font-bold text-white">
                      Deterministic Diagnostic Findings
                    </h3>
                    {investigation.findings.map((f) => (
                      <DepthCard
                        key={f.id}
                        variant={f.severity === "critical" || f.severity === "high" ? "coral" : "default"}
                        className="p-5 sm:p-6"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                          <div className="flex items-center gap-2">
                            <SeverityPill severity={f.severity} />
                            <EpistemicPill status={f.epistemic_status} />
                          </div>
                          <span className="font-mono text-xs text-[#A6AEA9]">
                            Signal: {f.signal_strength}
                          </span>
                        </div>
                        <h4 className="font-display text-lg font-bold text-white">{f.title}</h4>
                        <p className="mt-1.5 text-sm text-[#A6AEA9] leading-relaxed max-w-3xl">{f.description}</p>
                        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-[#A6AEA9] pt-2 border-t border-white/10">
                          <span className="font-mono">
                            {f.signal_basis} • Source: {f.evidence_source}
                          </span>
                          {f.evidence.length > 0 && (
                            <button
                              type="button"
                              onClick={() => {
                                setEvidenceFilter(f.evidence[0].source);
                                setSubTab("evidence");
                              }}
                              className="text-[#B7FF3C] hover:underline cursor-pointer"
                            >
                              Inspect {f.evidence.length} evidence item(s) →
                            </button>
                          )}
                        </div>
                      </DepthCard>
                    ))}

                    {/* Config & Audit Correlations */}
                    <DepthCard className="space-y-3">
                      <div className="flex items-center gap-2">
                        <GitCommitHorizontal className="h-5 w-5 text-[#B7FF3C]" />
                        <h3 className="font-display text-lg font-semibold text-white">
                          Flagsmith Config & Audit History Correlation
                        </h3>
                      </div>
                      {investigation.config_correlations.length === 0 ? (
                        <p className="text-sm text-[#A6AEA9]">
                          No Flagsmith audit or feature version history events were returned for this experiment.
                        </p>
                      ) : (
                        <div className="space-y-3">
                          {investigation.config_correlations.map((c) => (
                            <div
                              key={c.event_id}
                              className="rounded-xl border border-white/10 bg-[#050606]/70 p-3.5 space-y-1.5"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                <span className="font-mono text-[#B7FF3C]">
                                  {c.temporal_relation.replace("_", " ")} • {c.related_object_type}
                                </span>
                                <span className="text-[#A6AEA9]">
                                  {c.timestamp ? new Date(c.timestamp).toLocaleString() : "Timestamp unknown"}
                                </span>
                              </div>
                              <p className="text-sm font-medium text-white">{c.log_message}</p>
                              <p className="text-xs text-[#A6AEA9]">{c.correlation_assessment}</p>
                              <div className="text-[11px] font-mono text-white/70">
                                Actor: {c.actor || "unknown"} • Causal proof established:{" "}
                                {c.is_causal_proven ? "Yes" : "No (temporal correlation only)"}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </DepthCard>
                  </div>

                  {/* AI Explanation + Unknowns */}
                  <div className="lg:col-span-5 space-y-4">
                    <DepthCard variant="lime" className="space-y-4">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <Bot className="h-5 w-5 text-[#B7FF3C]" />
                          <h3 className="font-display text-lg font-semibold text-white">
                            AI Investigation Narrative
                          </h3>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 justify-end">
                          <span className="rounded-md border border-white/15 bg-[#050606]/80 px-2 py-0.5 font-mono text-[11px] text-[#A6AEA9]">
                            {investigation.ai_explanation.status === "generated"
                              ? `${investigation.ai_explanation.provider}/${investigation.ai_explanation.actual_model || investigation.ai_explanation.model}`
                              : "Deterministic Narrative"}
                          </span>
                          {investigation.ai_explanation.status === "generated" &&
                            investigation.ai_explanation.fallback_used && (
                              <span className="rounded-md border border-amber-400/35 bg-amber-400/10 px-2 py-0.5 font-mono text-[11px] text-amber-300">
                                Fallback ({investigation.ai_explanation.attempts_count || 1} tries)
                              </span>
                            )}
                        </div>
                      </div>

                      <p className="text-sm font-medium text-white">
                        {investigation.ai_explanation.executive_summary}
                      </p>
                      <p className="text-sm text-[#A6AEA9] leading-relaxed">
                        {investigation.ai_explanation.what_happened}
                      </p>

                      {investigation.ai_explanation.implications.length > 0 && (
                        <div className="space-y-1.5 pt-2 border-t border-white/10">
                          <h4 className="text-xs font-semibold text-white">Product Implications</h4>
                          <ul className="list-disc pl-4 space-y-1 text-xs text-[#A6AEA9]">
                            {investigation.ai_explanation.implications.map((imp, i) => (
                              <li key={i}>{imp}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {investigation.ai_explanation.recommended_next_steps.length > 0 && (
                        <div className="space-y-1.5 pt-2 border-t border-white/10">
                          <h4 className="text-xs font-semibold text-[#B7FF3C]">Recommended Next Steps</h4>
                          <ul className="list-disc pl-4 space-y-1 text-xs text-white/85">
                            {investigation.ai_explanation.recommended_next_steps.map((step, i) => (
                              <li key={i}>{step}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {investigation.ai_explanation.error_detail && (
                        <p className="text-[11px] font-mono text-[#A6AEA9]">
                          Note: {investigation.ai_explanation.error_detail}
                        </p>
                      )}
                    </DepthCard>

                    {/* Unknowns & Missing Information */}
                    <DepthCard className="space-y-3">
                      <div className="flex items-center gap-2">
                        <HelpCircle className="h-5 w-5 text-amber-300" />
                        <h3 className="font-display text-base font-semibold text-white">
                          Unknowns & Missing Information
                        </h3>
                      </div>
                      {investigation.unknowns_and_gaps.length === 0 &&
                      investigation.ai_explanation.uncertainty_notes.length === 0 ? (
                        <p className="text-xs text-[#A6AEA9]">
                          All primary Flagsmith telemetry endpoints responded cleanly.
                        </p>
                      ) : (
                        <ul className="space-y-2 text-xs text-[#A6AEA9]">
                          {Array.from(
                            new Set([
                              ...investigation.unknowns_and_gaps,
                              ...investigation.ai_explanation.uncertainty_notes,
                            ])
                          ).map((gap, idx) => (
                            <li
                              key={idx}
                              className="rounded-lg border border-white/10 bg-[#050606]/70 px-3 py-2"
                            >
                              {gap}
                            </li>
                          ))}
                        </ul>
                      )}
                    </DepthCard>
                  </div>
                </div>
              </div>
            )}

            {subTab === "evidence" && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h3 className="font-display text-lg font-semibold text-white">
                      Evidence Explorer
                    </h3>
                    <p className="text-xs text-[#A6AEA9]">
                      {investigation.source_mode === "demo"
                        ? "Distinguishes simulated demo fixtures from locally calculated deterministic findings"
                        : "Inspect retrieved Flagsmith API payloads and locally calculated evidence backing every finding"}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() => setEvidenceFilter("all")}
                      className={`rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer ${
                        evidenceFilter === "all"
                          ? "bg-[#B7FF3C] text-[#050606]"
                          : "bg-[#111613] text-[#A6AEA9] border border-white/10"
                      }`}
                    >
                      All ({investigation.evidence_catalog.length})
                    </button>
                    {evidenceSources.map((src) => (
                      <button
                        key={src}
                        type="button"
                        onClick={() => setEvidenceFilter(src)}
                        className={`rounded-lg px-3 py-1.5 text-xs font-mono cursor-pointer ${
                          evidenceFilter === src
                            ? "bg-[#B7FF3C] text-[#050606] font-semibold"
                            : "bg-[#111613] text-[#A6AEA9] border border-white/10"
                        }`}
                      >
                        {src}
                      </button>
                    ))}
                  </div>
                </div>

                <DepthCard className="p-4 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                  <div>
                    <div className="font-semibold text-white mb-1.5">
                      {investigation.source_mode === "demo"
                        ? "Simulated Fixture Sources Loaded"
                        : "Retrieved Flagsmith Sources"}
                    </div>
                    <ul className="space-y-1 font-mono text-[#B7FF3C]">
                      {(investigation.retrieved_sources || []).map((s, idx) => (
                        <li key={idx}>• {s}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <div className="font-semibold text-white mb-1.5">Unavailable / Omitted Sources</div>
                    {investigation.unavailable_sources.length === 0 ? (
                      <p className="text-[#A6AEA9]">None — all expected sources present.</p>
                    ) : (
                      <ul className="space-y-1 font-mono text-[#FF786E]">
                        {investigation.unavailable_sources.map((s, idx) => (
                          <li key={idx}>• {s}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </DepthCard>

                <div className="space-y-3">
                  {filteredEvidence.map((ev) => (
                    <DepthCard key={ev.id} className="space-y-2.5 p-5">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                          <Database className="h-4 w-4 text-[#B7FF3C]" />
                          <span
                            className={`rounded px-2 py-0.5 font-mono text-[11px] border ${
                              ev.source_kind === "simulated_fixture"
                                ? "border-amber-400/35 bg-amber-400/10 text-amber-200"
                                : ev.source_kind === "live_flagsmith_api"
                                ? "border-[#B7FF3C]/35 bg-[#B7FF3C]/10 text-[#B7FF3C]"
                                : "border-white/20 bg-white/10 text-white"
                            }`}
                          >
                            {ev.source_kind === "simulated_fixture"
                              ? "Simulated Fixture"
                              : ev.source_kind === "live_flagsmith_api"
                              ? "Live Flagsmith API"
                              : "Local Computation"}
                          </span>
                          <span className="font-mono font-semibold text-white">{ev.source}</span>
                          <span className="font-mono text-[#A6AEA9]">{ev.endpoint_or_origin}</span>
                        </div>
                        <span className="text-[#A6AEA9]">
                          {ev.timestamp ? new Date(ev.timestamp).toLocaleString() : "No timestamp"}
                        </span>
                      </div>
                      <p className="text-sm text-white">{ev.summary}</p>
                      {ev.raw_excerpt != null && (
                        <pre className="rounded-xl border border-white/10 bg-[#050606] p-3 text-xs font-mono text-[#B7FF3C]/90 overflow-x-auto max-h-64">
                          {typeof ev.raw_excerpt === "string"
                            ? ev.raw_excerpt
                            : JSON.stringify(ev.raw_excerpt, null, 2)}
                        </pre>
                      )}
                    </DepthCard>
                  ))}
                </div>
              </div>
            )}

            {subTab === "approvals" && (
              <div className="space-y-4">
                <DepthCard>
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                    <div>
                      <h3 className="font-display text-lg font-semibold text-white">
                        Human Approval & Safe Action Execution
                      </h3>
                      <p className="text-xs text-[#A6AEA9] mt-0.5">
                        External Flagsmith lifecycle operations never execute automatically. Explicit human approval is required.
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <label className="text-xs text-[#A6AEA9]">Reviewer:</label>
                      <input
                        type="text"
                        value={operatorName}
                        onChange={(e) => setOperatorName(e.target.value)}
                        className="rounded-lg border border-white/15 bg-[#050606] px-3 py-1.5 text-xs text-white focus:border-[#B7FF3C] focus:outline-none"
                      />
                    </div>
                  </div>
                  <div className="mt-3">
                    <input
                      type="text"
                      value={decisionNote}
                      onChange={(e) => setDecisionNote(e.target.value)}
                      placeholder="Optional operator rationale / audit note before approving or rejecting..."
                      className="w-full rounded-xl border border-white/10 bg-[#050606] px-3.5 py-2 text-sm text-white placeholder:text-[#A6AEA9]/60 focus:border-[#B7FF3C] focus:outline-none"
                    />
                  </div>
                  {approvalFeedback && (
                    <div className="mt-3 rounded-xl border border-[#B7FF3C]/30 bg-[#B7FF3C]/10 px-4 py-2.5 text-xs text-[#B7FF3C]">
                      {approvalFeedback}
                    </div>
                  )}
                </DepthCard>

                <div className="space-y-4">
                  {investigation.recommendations.map((rec) => {
                    const isPending = rec.approval_status === "pending";
                    return (
                      <DepthCard key={rec.id} className="space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="font-display text-base font-semibold text-white">
                              {rec.title}
                            </span>
                            <span
                              className={`rounded-md border px-2 py-0.5 font-mono text-[11px] ${
                                rec.supported_for_execution
                                  ? "border-[#B7FF3C]/35 bg-[#B7FF3C]/10 text-[#B7FF3C]"
                                  : "border-white/15 bg-white/5 text-[#A6AEA9]"
                              }`}
                            >
                              {rec.supported_for_execution ? "Supported Flagsmith Action" : "Proposal-Only"}
                            </span>
                          </div>
                          <span className="rounded-full border border-white/15 bg-[#050606] px-3 py-0.5 font-mono text-xs text-white capitalize">
                            Status: {rec.approval_status.replace("_", " ")}
                          </span>
                        </div>

                        <p className="text-sm text-[#A6AEA9]">{rec.reasoning}</p>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                          <div className="rounded-lg border border-white/10 bg-[#050606]/60 p-3">
                            <span className="text-white font-semibold">Expected Impact: </span>
                            <span className="text-[#A6AEA9]">{rec.expected_impact}</span>
                          </div>
                          <div className="rounded-lg border border-white/10 bg-[#050606]/60 p-3">
                            <span className="text-white font-semibold">Safety Note: </span>
                            <span className="text-[#A6AEA9]">{rec.risk_note}</span>
                          </div>
                        </div>

                        {rec.verified_state && (
                          <div className="rounded-xl border border-[#B7FF3C]/25 bg-[#050606] p-3 text-xs font-mono text-[#B7FF3C]">
                            Verified Flagsmith State: {JSON.stringify(rec.verified_state)}
                          </div>
                        )}

                        {canDecide && isPending && rec.approval_id && (
                          <div className="flex flex-wrap items-center gap-3 pt-2">
                            <button
                              type="button"
                              disabled={approvalBusyId === rec.approval_id}
                              onClick={() => handleApproval(rec.approval_id!, "approve")}
                              className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] disabled:opacity-50 cursor-pointer"
                            >
                              <CheckCircle2 className="h-4 w-4" />
                              Approve for audit
                            </button>
                            <button
                              type="button"
                              disabled={approvalBusyId === rec.approval_id}
                              onClick={() => handleApproval(rec.approval_id!, "reject")}
                              className="inline-flex items-center gap-2 rounded-xl border border-[#FF786E]/40 bg-[#FF786E]/10 px-4 py-2 text-xs font-semibold text-[#FF786E] hover:bg-[#FF786E]/20 disabled:opacity-50 cursor-pointer"
                            >
                              <XCircle className="h-4 w-4" />
                              Reject Proposal
                            </button>
                          </div>
                        )}
                      </DepthCard>
                    );
                  })}
                </div>
              </div>
            )}
          </>
        )
      )}
    </div>
  );
}
