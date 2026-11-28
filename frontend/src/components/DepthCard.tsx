import { useEffect, useState, type ReactNode } from "react";
import { motion, useReducedMotion } from "framer-motion";

interface DepthCardProps {
  children: ReactNode;
  variant?: "default" | "lime" | "coral";
  className?: string;
  interactive?: boolean;
  delay?: number;
}

export function DepthCard({
  children,
  variant = "default",
  className = "",
  interactive = false,
  delay = 0,
}: DepthCardProps) {
  const prefersReduced = useReducedMotion();
  const surfaceClass =
    variant === "lime"
      ? "glass-3d-lime"
      : variant === "coral"
      ? "glass-3d-coral"
      : "glass-3d";

  const topAccent =
    variant === "lime"
      ? "from-transparent via-[#B7FF3C]/40 to-transparent"
      : variant === "coral"
      ? "from-transparent via-[#FF786E]/45 to-transparent"
      : "from-transparent via-white/15 to-transparent";

  return (
    <motion.div
      initial={prefersReduced ? false : { opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, delay, ease: [0.22, 1, 0.36, 1] }}
      whileHover={
        interactive && !prefersReduced
          ? { y: -3, transition: { duration: 0.2 } }
          : undefined
      }
      className={`relative overflow-hidden rounded-2xl p-5 sm:p-6 ${surfaceClass} ${className}`}
    >
      <div
        className={`pointer-events-none absolute inset-x-8 top-0 h-px bg-gradient-to-r ${topAccent}`}
        aria-hidden="true"
      />
      {children}
    </motion.div>
  );
}

export function AnimatedNumber({
  value,
  suffix = "",
  decimals = 0,
}: {
  value: number;
  suffix?: string;
  decimals?: number;
}) {
  const prefersReduced = useReducedMotion();
  const [display, setDisplay] = useState(prefersReduced ? value : 0);

  useEffect(() => {
    if (prefersReduced) {
      setDisplay(value);
      return;
    }
    const start = performance.now();
    const duration = 650;
    let frame = 0;

    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      setDisplay(value * eased);
      if (progress < 1) {
        frame = requestAnimationFrame(tick);
      }
    };

    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [value, prefersReduced]);

  const formatted =
    decimals > 0 ? display.toFixed(decimals) : Math.round(display).toLocaleString();

  return (
    <span className="tabular-nums">
      {formatted}
      {suffix}
    </span>
  );
}
