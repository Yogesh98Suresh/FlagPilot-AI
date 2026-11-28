import { motion, useReducedMotion } from "framer-motion";
import type { VariantSummary } from "../types";

interface EvidenceChartProps {
  variants: VariantSummary[];
  srmImbalanced?: boolean;
  srmChi2?: number | null;
  srmPDisplay?: string | null;
}

function intervalsOverlap(variants: VariantSummary[]): boolean {
  const withCis = variants.filter((v) => v.ci_low != null && v.ci_high != null);
  for (let i = 0; i < withCis.length; i++) {
    for (let j = i + 1; j < withCis.length; j++) {
      const a = withCis[i];
      const b = withCis[j];
      if ((a.ci_low as number) <= (b.ci_high as number) && (b.ci_low as number) <= (a.ci_high as number)) {
        return true;
      }
    }
  }
  return false;
}

export function EvidenceChart({
  variants,
  srmImbalanced = false,
  srmChi2 = null,
  srmPDisplay = null,
}: EvidenceChartProps) {
  const prefersReduced = useReducedMotion();

  if (!variants.length) {
    return (
      <div className="rounded-xl border border-white/10 bg-[#0B0E0D] p-6 text-sm text-[#A6AEA9]">
        No variant telemetry available to chart.
      </div>
    );
  }

  const maxRate = Math.max(
    0.05,
    ...variants.map((v) => v.ci_high ?? v.conversion_rate ?? 0)
  );
  const hasCiData = variants.filter((v) => v.ci_low != null && v.ci_high != null).length >= 2;
  const ciOverlaps = hasCiData ? intervalsOverlap(variants) : false;

  let ciStatusLabel = "CI Telemetry Partial";
  let ciStatusClass = "border-white/15 bg-white/5 text-[#A6AEA9]";
  let ciExplanation =
    "95% Wilson confidence intervals summarize per-arm sampling precision; formal hypothesis tests and integrity checks are required before calling a winner.";

  if (srmImbalanced) {
    ciStatusLabel = ciOverlaps ? "Biased by SRM (Overlap)" : "Separated (Biased by SRM)";
    ciStatusClass = "border-[#FF786E]/40 bg-[#FF786E]/15 text-[#FF786E]";
    ciExplanation =
      "Severe Sample Ratio Mismatch biases raw conversion rates. Do not declare a winner even when 95% Wilson intervals do not overlap.";
  } else if (hasCiData && ciOverlaps) {
    ciStatusLabel = "Intervals Overlap";
    ciStatusClass = "border-amber-400/35 bg-amber-400/12 text-amber-300";
    ciExplanation =
      "95% Wilson intervals overlap across arms, reflecting sampling uncertainty. Non-overlapping intervals alone would still require formal testing and experiment validity checks.";
  } else if (hasCiData && !ciOverlaps) {
    ciStatusLabel = "Intervals Separated";
    ciStatusClass = "border-[#B7FF3C]/35 bg-[#B7FF3C]/12 text-[#B7FF3C]";
    ciExplanation =
      "95% Wilson intervals do not overlap, but interval separation alone does not establish statistical significance or validity — check formal hypothesis tests, sample power, and telemetry health.";
  }

  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
      {/* Traffic Allocation: Expected vs Actual */}
      <div className="glass-3d rounded-2xl p-6">
        <div className="flex items-center justify-between gap-2 mb-5">
          <div>
            <h4 className="font-display text-lg font-bold text-white">
              Traffic Split Integrity
            </h4>
            <p className="text-xs text-[#A6AEA9] mt-0.5">
              Expected Flagsmith allocation vs observed exposure share
              {srmChi2 != null && srmPDisplay ? ` • χ²=${srmChi2}, p=${srmPDisplay}` : ""}
            </p>
          </div>
          {srmImbalanced && (
            <span className="rounded-md border border-[#FF786E]/40 bg-[#FF786E]/15 px-2.5 py-1 text-xs font-semibold text-[#FF786E] shrink-0">
              SRM Skew Detected
            </span>
          )}
        </div>

        <div className="space-y-4">
          {variants.map((v) => {
            const expected = v.expected_weight_pct ?? 0;
            const actual = v.actual_share_pct ?? 0;
            const diff = Math.abs(actual - expected);
            const skewed = diff > 3.5;

            return (
              <div key={v.variant_id} className="space-y-1.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-white">
                    {v.name}
                    {v.is_control && (
                      <span className="ml-2 rounded bg-white/10 px-1.5 py-0.5 text-[11px] text-[#A6AEA9]">
                        Control
                      </span>
                    )}
                  </span>
                  <span className="font-mono text-[#A6AEA9]">
                    Actual {actual.toFixed(1)}% / Exp {expected.toFixed(1)}%
                    {v.actual_exposures != null && (
                      <span className="ml-2 text-white/70">({v.actual_exposures.toLocaleString()})</span>
                    )}
                  </span>
                </div>

                {/* Layered 3D-style dual track */}
                <div className="relative h-5 rounded-lg bg-[#050606] border border-white/10 shadow-inner overflow-hidden">
                  {/* Expected marker */}
                  {expected > 0 && (
                    <div
                      className="absolute top-0 bottom-0 w-0.5 bg-white/70 z-10"
                      style={{ left: `${Math.min(100, expected)}%` }}
                      title={`Expected ${expected}%`}
                    />
                  )}
                  <motion.div
                    initial={prefersReduced ? false : { width: 0 }}
                    animate={{ width: `${Math.min(100, actual)}%` }}
                    transition={{ duration: 0.6, ease: "easeOut" }}
                    className={`h-full rounded-r-md ${
                      skewed
                        ? "bg-gradient-to-r from-[#FF786E]/70 to-[#FF786E] shadow-[0_0_16px_-4px_rgba(255,120,110,0.65)]"
                        : "bg-gradient-to-r from-[#8DDB27]/70 to-[#B7FF3C] shadow-[0_0_16px_-4px_rgba(183,255,60,0.55)]"
                    }`}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Conversion Rate + 95% Wilson CI */}
      <div className="glass-3d rounded-2xl p-6">
        <div className="flex items-start justify-between gap-2 mb-5">
          <div>
            <h4 className="font-display text-lg font-bold text-white">
              Conversion Rate & 95% Wilson CI
            </h4>
            <p className="text-xs text-[#A6AEA9] mt-0.5 max-w-xl">{ciExplanation}</p>
          </div>
          <span className={`rounded-md border px-2.5 py-1 text-xs font-semibold shrink-0 ${ciStatusClass}`}>
            {ciStatusLabel}
          </span>
        </div>

        <div className="space-y-4">
          {variants.map((v) => {
            const rate = v.conversion_rate ?? 0;
            const ciLow = v.ci_low ?? rate;
            const ciHigh = v.ci_high ?? rate;
            const barWidth = (rate / maxRate) * 100;
            const lowLeft = (ciLow / maxRate) * 100;
            const ciSpan = Math.max(1, ((ciHigh - ciLow) / maxRate) * 100);

            return (
              <div key={v.variant_id} className="space-y-1.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-white">{v.name}</span>
                  <span className="font-mono text-[#B7FF3C]">
                    {v.conversion_rate != null ? `${(rate * 100).toFixed(2)}%` : "N/A"}
                    {v.ci_low != null && v.ci_high != null && (
                      <span className="ml-2 text-[#A6AEA9]">
                        [{(ciLow * 100).toFixed(1)}%–{(ciHigh * 100).toFixed(1)}%]
                      </span>
                    )}
                  </span>
                </div>

                <div className="relative h-5 rounded-lg bg-[#050606] border border-white/10 shadow-inner overflow-hidden">
                  <motion.div
                    initial={prefersReduced ? false : { width: 0 }}
                    animate={{ width: `${Math.min(100, barWidth)}%` }}
                    transition={{ duration: 0.6, ease: "easeOut" }}
                    className={`h-full ${
                      v.is_control
                        ? "bg-white/25"
                        : "bg-gradient-to-r from-[#8DDB27]/65 to-[#B7FF3C]/90 shadow-[0_0_14px_-4px_rgba(183,255,60,0.45)]"
                    }`}
                  />
                  {/* Wilson 95% CI whisker */}
                  {v.ci_low != null && v.ci_high != null && (
                    <div
                      className="absolute top-1/2 -translate-y-1/2 h-1.5 rounded-full bg-white/95 shadow-[0_0_10px_rgba(255,255,255,0.7)]"
                      style={{
                        left: `${Math.min(98, lowLeft)}%`,
                        width: `${Math.min(100 - lowLeft, ciSpan)}%`,
                      }}
                    />
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
