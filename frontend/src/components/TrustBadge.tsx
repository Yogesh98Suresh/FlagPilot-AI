import type { EpistemicStatus, FindingSeverity, RiskLevel, TrustVerdict } from "../types";

export function TrustBadge({ verdict }: { verdict: TrustVerdict }) {
  const styles: Record<TrustVerdict, string> = {
    TRUSTWORTHY: "bg-[#B7FF3C]/15 text-[#B7FF3C] border-[#B7FF3C]/40",
    CAUTION: "bg-amber-400/12 text-amber-300 border-amber-400/35",
    UNRELIABLE: "bg-[#FF786E]/15 text-[#FF786E] border-[#FF786E]/45",
    INSUFFICIENT_DATA: "bg-white/10 text-[#A6AEA9] border-white/20",
    UNKNOWN: "bg-white/10 text-[#A6AEA9] border-white/20",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold tracking-wide ${styles[verdict]}`}
    >
      <span
        className="h-1.5 w-1.5 rounded-full"
        style={{
          backgroundColor:
            verdict === "TRUSTWORTHY"
              ? "#B7FF3C"
              : verdict === "UNRELIABLE"
              ? "#FF786E"
              : verdict === "CAUTION"
              ? "#FBBF24"
              : "#A6AEA9",
        }}
      />
      {verdict.replace("_", " ")}
    </span>
  );
}

export function RiskBadge({ risk }: { risk: RiskLevel }) {
  const styles: Record<RiskLevel, string> = {
    LOW: "bg-[#B7FF3C]/12 text-[#B7FF3C] border-[#B7FF3C]/30",
    MEDIUM: "bg-amber-400/12 text-amber-300 border-amber-400/30",
    HIGH: "bg-[#FF786E]/12 text-[#FF786E] border-[#FF786E]/35",
    CRITICAL: "bg-[#FF786E]/20 text-[#FF786E] border-[#FF786E]/60",
    UNKNOWN: "bg-white/10 text-[#A6AEA9] border-white/15",
  };
  return (
    <span className={`inline-flex items-center rounded-lg border px-2.5 py-0.5 text-xs font-medium ${styles[risk]}`}>
      Risk: {risk}
    </span>
  );
}

export function SeverityPill({ severity }: { severity: FindingSeverity }) {
  const styles: Record<FindingSeverity, string> = {
    critical: "bg-[#FF786E]/20 text-[#FF786E] border-[#FF786E]/50",
    high: "bg-[#FF786E]/12 text-[#FF786E] border-[#FF786E]/35",
    medium: "bg-amber-400/12 text-amber-300 border-amber-400/30",
    low: "bg-white/8 text-[#A6AEA9] border-white/15",
    info: "bg-[#B7FF3C]/12 text-[#B7FF3C] border-[#B7FF3C]/30",
  };
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium capitalize ${styles[severity]}`}>
      {severity}
    </span>
  );
}

export function EpistemicPill({ status }: { status: EpistemicStatus }) {
  const labelMap: Record<EpistemicStatus, string> = {
    CONFIRMED_FACT: "Confirmed Fact",
    HEURISTIC: "Statistical Heuristic",
    POSSIBLE_EXPLANATION: "Possible Explanation",
    INSUFFICIENT_DATA: "Insufficient Data",
  };
  const styleMap: Record<EpistemicStatus, string> = {
    CONFIRMED_FACT: "bg-white/10 text-white border-white/20",
    HEURISTIC: "bg-[#B7FF3C]/10 text-[#B7FF3C] border-[#B7FF3C]/25",
    POSSIBLE_EXPLANATION: "bg-amber-400/10 text-amber-200 border-amber-400/25",
    INSUFFICIENT_DATA: "bg-[#FF786E]/10 text-[#FF786E] border-[#FF786E]/30",
  };
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${styleMap[status]}`}>
      {labelMap[status]}
    </span>
  );
}
