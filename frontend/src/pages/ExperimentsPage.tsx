import { useEffect, useState } from "react";
import { AlertCircle, FlaskConical, Play, Search, ShieldAlert, RefreshCw } from "lucide-react";
import { apiClient } from "../api/client";
import { DepthCard } from "../components/DepthCard";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import type { ExperimentDetail, ExperimentSummary, ModePreference } from "../types";

interface ExperimentsPageProps {
  modePreference: ModePreference;
  onStartInvestigation: (experimentId: string, environmentKey?: string) => void;
  investigatingId: string | null;
}

export function ExperimentsPage({
  modePreference,
  onStartInvestigation,
  investigatingId,
}: ExperimentsPageProps) {
  const [experiments, setExperiments] = useState<ExperimentSummary[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [effectiveMode, setEffectiveMode] = useState<string>("demo");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ExperimentDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const loadExperiments = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.listExperiments(modePreference);
      setExperiments(res.experiments);
      setWarnings(res.warnings);
      setEffectiveMode(res.mode);
      if (res.experiments.length > 0 && !selectedId) {
        setSelectedId(res.experiments[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load experiments");
      setExperiments([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setSelectedId(null);
    setDetail(null);
    loadExperiments();
  }, [modePreference]);

  useEffect(() => {
    if (!selectedId) return;
    const match = experiments.find((e) => e.id === selectedId);
    setDetailLoading(true);
    apiClient
      .getExperiment(selectedId, modePreference, match?.environment_key)
      .then((d) => setDetail(d))
      .catch(() => setDetail(null))
      .finally(() => setDetailLoading(false));
  }, [selectedId, modePreference]);

  const filtered = experiments.filter((e) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return (
      e.name.toLowerCase().includes(q) ||
      (e.feature_name || "").toLowerCase().includes(q) ||
      (e.scenario_tag || "").toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl sm:text-4xl font-bold text-white tracking-[-0.025em]">
            Flagsmith Experiments
          </h1>
          <p className="text-sm text-[#A6AEA9] mt-1">
            Inspect multivariate variants, metric health, and missing telemetry before starting an investigation.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <div className="relative">
            <Search className="h-4 w-4 text-[#A6AEA9] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter experiments or flags..."
              className="rounded-xl border border-white/10 bg-[#0B0E0D] pl-9 pr-4 py-2 text-sm text-white placeholder:text-[#A6AEA9]/60 focus:border-[#B7FF3C]/60 focus:outline-none"
            />
          </div>
          <button
            type="button"
            onClick={loadExperiments}
            className="rounded-xl border border-white/10 bg-[#111613] p-2.5 text-white hover:border-[#B7FF3C]/40 cursor-pointer"
            title="Refresh experiments"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin text-[#B7FF3C]" : ""}`} />
          </button>
        </div>
      </div>

      {warnings.length > 0 && (
        <div className="rounded-xl border border-[#B7FF3C]/25 bg-[#B7FF3C]/8 px-4 py-3 text-xs text-[#B7FF3C] flex items-center gap-2.5">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{warnings.join(" • ")}</span>
        </div>
      )}

      {error && (
        <DepthCard variant="coral">
          <p className="text-sm font-medium text-[#FF786E]">{error}</p>
        </DepthCard>
      )}

      {loading ? (
        <LoadingSkeleton rows={4} />
      ) : filtered.length === 0 ? (
        <DepthCard>
          <div className="text-center py-8 space-y-2">
            <FlaskConical className="h-8 w-8 text-[#A6AEA9] mx-auto" />
            <h3 className="font-display text-lg font-semibold text-white">No experiments available</h3>
            <p className="text-sm text-[#A6AEA9]">
              {effectiveMode === "unconfigured"
                ? "Configure FLAGSMITH_API_TOKEN in backend .env or enable Demo Mode."
                : "No experiments matched your current filter."}
            </p>
          </div>
        </DepthCard>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Experiment List */}
          <div className="lg:col-span-5 xl:col-span-4 space-y-3">
            {filtered.map((exp) => {
              const isSelected = selectedId === exp.id;
              return (
                <button
                  key={exp.id}
                  type="button"
                  onClick={() => setSelectedId(exp.id)}
                  className={`w-full text-left rounded-2xl p-4 sm:p-5 transition-all cursor-pointer ${
                    isSelected
                      ? "glass-3d-lime"
                      : "glass-3d hover:border-white/25"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="font-display text-lg font-bold text-white">{exp.name}</h3>
                      <p className="font-mono text-xs text-[#A6AEA9] mt-0.5">
                        flag: {exp.feature_name || "unlinked"}
                      </p>
                    </div>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${
                        exp.status === "running"
                          ? "bg-[#B7FF3C]/15 text-[#B7FF3C] border border-[#B7FF3C]/30"
                          : "bg-white/10 text-[#A6AEA9]"
                      }`}
                    >
                      {exp.status}
                    </span>
                  </div>

                  {exp.scenario_tag && (
                    <div className="mt-2.5 inline-block rounded-md border border-white/10 bg-[#050606]/80 px-2 py-0.5 text-[11px] text-[#A6AEA9]">
                      {exp.scenario_tag}
                    </div>
                  )}

                  <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-[#A6AEA9]">
                    <span>{exp.variant_count} variants</span>
                    <span>{exp.metric_count} metrics</span>
                    <span>
                      {exp.total_exposures != null
                        ? `${exp.total_exposures.toLocaleString()} exposures`
                        : "Exposures unavailable"}
                    </span>
                  </div>

                  {exp.missing_data_reasons.length > 0 && (
                    <div className="mt-2.5 flex items-center gap-1.5 text-xs text-[#FF786E]">
                      <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                      <span className="truncate">{exp.missing_data_reasons[0]}</span>
                    </div>
                  )}
                </button>
              );
            })}
          </div>

          {/* Detail & Launch Panel */}
          <div className="lg:col-span-7 xl:col-span-8">
            {detailLoading ? (
              <LoadingSkeleton rows={2} />
            ) : detail ? (
              <DepthCard variant="default" className="space-y-6 sticky top-24 p-6 sm:p-7">
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 border-b border-white/10 pb-5">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="rounded-md bg-white/10 px-2 py-0.5 font-mono text-xs text-[#A6AEA9]">
                        {detail.environment_name}
                      </span>
                      <span className="rounded-md border border-[#B7FF3C]/30 bg-[#B7FF3C]/10 px-2 py-0.5 font-mono text-xs text-[#B7FF3C]">
                        {detail.source_mode.toUpperCase()}
                      </span>
                    </div>
                    <h2 className="font-display text-2xl sm:text-3xl font-bold text-white mt-2">{detail.name}</h2>
                    {detail.description && (
                      <p className="text-sm text-[#A6AEA9] mt-1 max-w-2xl">{detail.description}</p>
                    )}
                  </div>

                  <button
                    type="button"
                    disabled={investigatingId === detail.id}
                    onClick={() => onStartInvestigation(detail.id, detail.environment_key)}
                    className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#B7FF3C] px-6 py-3.5 text-sm font-bold text-[#050606] shadow-[0_0_28px_-6px_rgba(183,255,60,0.85)] hover:bg-[#8DDB27] disabled:opacity-60 transition-all shrink-0 cursor-pointer"
                  >
                    <Play className="h-4 w-4 fill-current" />
                    {investigatingId === detail.id ? "Investigating..." : "Start AI Investigation"}
                  </button>
                </div>

                {/* Variants table */}
                <div>
                  <h3 className="font-display text-sm font-semibold text-white mb-3">
                    Configured Variants & Telemetry
                  </h3>
                  {detail.variants.length === 0 ? (
                    <p className="text-xs text-[#FF786E]">No variants returned by Flagsmith.</p>
                  ) : (
                    <div className="overflow-x-auto rounded-xl border border-white/10 bg-[#050606]/70">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-white/10 text-[#A6AEA9]">
                          <tr>
                            <th className="px-3.5 py-2.5 font-medium">Variant</th>
                            <th className="px-3.5 py-2.5 font-medium">Expected Split</th>
                            <th className="px-3.5 py-2.5 font-medium">Exposures</th>
                            <th className="px-3.5 py-2.5 font-medium">Conversions</th>
                            <th className="px-3.5 py-2.5 font-medium">Raw Rate</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/5">
                          {detail.variants.map((v) => (
                            <tr key={v.variant_id} className="text-white">
                              <td className="px-3.5 py-2.5 font-medium">{v.name}</td>
                              <td className="px-3.5 py-2.5 font-mono text-[#A6AEA9]">
                                {v.expected_weight_pct != null ? `${v.expected_weight_pct}%` : "Unavailable"}
                              </td>
                              <td className="px-3.5 py-2.5 font-mono">
                                {v.actual_exposures != null ? v.actual_exposures.toLocaleString() : "Missing"}
                              </td>
                              <td className="px-3.5 py-2.5 font-mono">
                                {v.conversions != null ? v.conversions.toLocaleString() : "Missing"}
                              </td>
                              <td className="px-3.5 py-2.5 font-mono text-[#B7FF3C]">
                                {v.conversion_rate != null ? `${(v.conversion_rate * 100).toFixed(2)}%` : "N/A"}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

                {/* Metrics & Missing Data */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="rounded-xl border border-white/10 bg-[#050606]/60 p-4">
                    <h4 className="text-xs font-semibold text-white mb-2">Attached Metrics</h4>
                    {detail.metrics.length === 0 ? (
                      <p className="text-xs text-[#FF786E]">No metrics attached.</p>
                    ) : (
                      <ul className="space-y-2">
                        {detail.metrics.map((m) => (
                          <li key={m.metric_id} className="flex items-center justify-between text-xs">
                            <span className="text-white truncate">{m.name}</span>
                            <span className={`font-mono ${m.has_data ? "text-[#B7FF3C]" : "text-[#FF786E]"}`}>
                              {m.total_events != null ? `${m.total_events.toLocaleString()} events` : "No data"}
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div className="rounded-xl border border-white/10 bg-[#050606]/60 p-4">
                    <h4 className="text-xs font-semibold text-white mb-2">Config & Audit Context</h4>
                    <p className="text-xs text-[#A6AEA9]">
                      Feature versions retrieved: <span className="text-white font-mono">{detail.feature_versions.length}</span>
                    </p>
                    <p className="text-xs text-[#A6AEA9] mt-1">
                      Audit events retrieved: <span className="text-white font-mono">{detail.audit_events.length}</span>
                    </p>
                    {detail.missing_data_reasons.length > 0 && (
                      <p className="text-xs text-[#FF786E] mt-2">
                        Missing/Gap: {detail.missing_data_reasons.join("; ")}
                      </p>
                    )}
                  </div>
                </div>
              </DepthCard>
            ) : (
              <DepthCard>
                <p className="text-sm text-[#A6AEA9]">Select an experiment to inspect its Flagsmith context.</p>
              </DepthCard>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
