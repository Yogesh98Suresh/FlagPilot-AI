import { motion } from "framer-motion";

/**
 * Geometric pixel-art inspired FlagPilot crest.
 * Combines a crisp telemetry flag & radar grid in electric lime.
 */
export function PixelLogoMark({ size = 34 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className="shrink-0"
      aria-hidden="true"
    >
      <rect x="1" y="1" width="30" height="30" rx="7" fill="#0B0E0D" stroke="rgba(183,255,60,0.35)" />
      {/* Pixel flag mast */}
      <rect x="8" y="7" width="3" height="18" fill="#FFFFFF" />
      {/* Pixel flag body */}
      <rect x="11" y="7" width="4" height="4" fill="#B7FF3C" />
      <rect x="15" y="7" width="4" height="4" fill="#B7FF3C" />
      <rect x="19" y="9" width="4" height="4" fill="#8DDB27" />
      <rect x="11" y="11" width="4" height="4" fill="#8DDB27" />
      <rect x="15" y="11" width="4" height="4" fill="#B7FF3C" />
      <rect x="19" y="13" width="4" height="3" fill="#B7FF3C" />
      {/* Pixel scanner corner */}
      <rect x="21" y="21" width="3" height="3" fill="#B7FF3C" />
      <rect x="17" y="21" width="3" height="3" fill="rgba(183,255,60,0.35)" />
      <rect x="21" y="17" width="3" height="3" fill="rgba(183,255,60,0.35)" />
    </svg>
  );
}

/**
 * Tasteful 3x3 pixel matrix indicator for live investigation status.
 */
export function PixelStatusMatrix({
  tone = "lime",
  pulse = true,
}: {
  tone?: "lime" | "coral" | "muted";
  pulse?: boolean;
}) {
  const activeColor =
    tone === "coral" ? "#FF786E" : tone === "lime" ? "#B7FF3C" : "#A6AEA9";

  const cells = [1, 0, 1, 0, 1, 0, 1, 0, 1];

  return (
    <div className="grid grid-cols-3 gap-[2px]" aria-hidden="true">
      {cells.map((active, idx) => (
        <motion.span
          key={idx}
          className="block h-[4px] w-[4px] rounded-[1px]"
          style={{
            backgroundColor: active ? activeColor : "rgba(255,255,255,0.12)",
          }}
          animate={
            pulse && active
              ? { opacity: [0.45, 1, 0.45] }
              : { opacity: active ? 1 : 0.25 }
          }
          transition={{
            duration: 1.8,
            repeat: Infinity,
            delay: idx * 0.14,
            ease: "easeInOut",
          }}
        />
      ))}
    </div>
  );
}

/**
 * Tiny pixel telemetry motif for empty states and investigation headers.
 */
export function PixelInvestigationMotif() {
  return (
    <div className="inline-flex items-center gap-1.5" aria-hidden="true">
      <span className="h-2 w-2 rounded-[1px] bg-[#B7FF3C]" />
      <span className="h-2 w-2 rounded-[1px] bg-[#8DDB27]/70" />
      <span className="h-2 w-2 rounded-[1px] bg-white/25" />
      <span className="h-2 w-2 rounded-[1px] bg-[#FF786E]/80" />
    </div>
  );
}

/**
 * Lightweight, non-interactive corner pixel constellations for ambient depth.
 */
export function PixelBackdropClusters() {
  return (
    <div className="pointer-events-none fixed inset-0 overflow-hidden z-0" aria-hidden="true">
      {/* Top-right technical pixel cluster */}
      <svg
        className="absolute top-20 right-6 opacity-25 hidden md:block"
        width="108"
        height="72"
        viewBox="0 0 108 72"
        fill="none"
      >
        <rect x="84" y="0" width="4" height="4" fill="#B7FF3C" />
        <rect x="96" y="12" width="4" height="4" fill="#B7FF3C" fillOpacity="0.45" />
        <rect x="72" y="12" width="4" height="4" fill="#FFFFFF" fillOpacity="0.2" />
        <rect x="84" y="24" width="4" height="4" fill="#8DDB27" fillOpacity="0.6" />
        <rect x="60" y="24" width="4" height="4" fill="#B7FF3C" fillOpacity="0.3" />
        <rect x="96" y="36" width="4" height="4" fill="#FFFFFF" fillOpacity="0.15" />
      </svg>

      {/* Bottom-left technical pixel cluster */}
      <svg
        className="absolute bottom-14 left-6 opacity-20 hidden md:block"
        width="96"
        height="64"
        viewBox="0 0 96 64"
        fill="none"
      >
        <rect x="0" y="48" width="4" height="4" fill="#B7FF3C" />
        <rect x="12" y="36" width="4" height="4" fill="#8DDB27" fillOpacity="0.55" />
        <rect x="24" y="48" width="4" height="4" fill="#FFFFFF" fillOpacity="0.2" />
        <rect x="12" y="24" width="4" height="4" fill="#FF786E" fillOpacity="0.4" />
        <rect x="36" y="36" width="4" height="4" fill="#B7FF3C" fillOpacity="0.25" />
      </svg>
    </div>
  );
}
