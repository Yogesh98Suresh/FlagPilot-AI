import { useEffect, useRef, useState } from "react";
import { Menu, X, ShieldCheck, FlaskConical, Flag, Activity, History, Settings as SettingsIcon } from "lucide-react";
import { PixelLogoMark, PixelStatusMatrix } from "./PixelMotifs";
import type { ConnectionTestResponse, ModePreference } from "../types";

export type NavTab = "overview" | "experiments" | "features" | "investigations" | "history" | "settings";

interface TopNavProps {
  activeTab: NavTab;
  onNavigate: (tab: NavTab) => void;
  connection: ConnectionTestResponse | null;
  modePreference: ModePreference;
  onModeChange: (mode: ModePreference) => void;
}

const NAV_ITEMS: Array<{ id: NavTab; label: string; icon: typeof Activity }> = [
  { id: "overview", label: "Overview", icon: Activity },
  { id: "experiments", label: "Experiments", icon: FlaskConical },
  { id: "features", label: "Features", icon: Flag },
  { id: "investigations", label: "Investigations", icon: ShieldCheck },
  { id: "history", label: "History", icon: History },
  { id: "settings", label: "Settings", icon: SettingsIcon },
];

export function TopNav({
  activeTab,
  onNavigate,
  connection,
  modePreference,
  onModeChange,
}: TopNavProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const mobileToggleRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMobileOpen(false);
        mobileToggleRef.current?.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen]);

  const isHealthy = Boolean(connection?.connected);
  const statusTone =
    !connection || !connection.connected
      ? "coral"
      : connection.mode === "live"
      ? "lime"
      : "lime";

  const statusText = !connection
    ? "Checking..."
    : connection.mode === "demo"
    ? "Demo Sandbox"
    : connection.connected
    ? "Flagsmith Live"
    : "Disconnected";

  return (
    <header className="sticky top-0 z-50 border-b border-white/10 bg-[#050606]/85 backdrop-blur-xl">
      <div className="mx-auto flex w-full max-w-[1840px] items-center justify-between gap-4 px-4 py-3 sm:px-5 lg:px-7 xl:px-8">
        {/* Brand Identity */}
        <button
          type="button"
          onClick={() => onNavigate("overview")}
          className="flex items-center gap-3 rounded-xl text-left group focus:outline-none focus-visible:ring-2 focus-visible:ring-[#B7FF3C]"
        >
          <PixelLogoMark size={36} />
          <div>
            <div className="flex items-center gap-2">
              <span className="font-display text-lg font-bold text-white group-hover:text-[#B7FF3C] transition-colors">
                FlagPilot AI
              </span>
              <span className="hidden sm:inline-block rounded-md border border-[#B7FF3C]/30 bg-[#B7FF3C]/10 px-1.5 py-0.5 font-mono text-[11px] font-medium text-[#B7FF3C]">
                v1.0
              </span>
            </div>
            <p className="hidden md:block text-xs text-[#A6AEA9]">
              Verify the experiment, not just the winner
            </p>
          </div>
        </button>

        {/* Desktop Horizontal Navigation */}
        <nav aria-label="Primary navigation" className="hidden lg:flex items-center gap-1 rounded-xl border border-white/10 bg-[#0B0E0D] p-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                aria-current={active ? "page" : undefined}
                onClick={() => onNavigate(item.id)}
                className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-all focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                  active
                    ? "bg-[#B7FF3C] text-[#050606] shadow-[0_0_20px_-6px_rgba(183,255,60,0.7)] font-semibold"
                    : "text-[#A6AEA9] hover:text-white hover:bg-white/5"
                }`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        {/* Right Controls: Mode Switch + Connection Status + Mobile Menu */}
        <div className="flex items-center gap-2.5">
          <div
            role="group"
            aria-label="Data source mode"
            className="hidden sm:flex items-center rounded-lg border border-white/10 bg-[#0B0E0D] p-0.5 text-xs"
          >
            {(["auto", "demo", "live"] as ModePreference[]).map((m) => (
              <button
                key={m}
                type="button"
                aria-pressed={modePreference === m}
                onClick={() => onModeChange(m)}
                className={`rounded-md px-2.5 py-1 capitalize transition-colors focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                  modePreference === m
                    ? "bg-white/15 text-white font-medium"
                    : "text-[#A6AEA9] hover:text-white"
                }`}
              >
                {m}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => onNavigate("settings")}
            className={`hidden md:flex items-center gap-2.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
              isHealthy
                ? "border-[#B7FF3C]/25 bg-[#111613] text-white hover:border-[#B7FF3C]/50"
                : "border-[#FF786E]/35 bg-[#FF786E]/10 text-[#FF786E] hover:border-[#FF786E]/60"
            }`}
            title={connection?.message || "Connection status"}
          >
            <PixelStatusMatrix tone={statusTone} pulse={isHealthy} />
            <span>{statusText}</span>
          </button>

          <button
            ref={mobileToggleRef}
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            className="lg:hidden rounded-lg border border-white/10 bg-[#111613] p-2 text-white hover:border-[#B7FF3C]/40 focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
            aria-label="Toggle navigation menu"
            aria-expanded={mobileOpen}
            aria-controls="mobile-nav-menu"
          >
            {mobileOpen ? <X className="h-5 w-5" aria-hidden="true" /> : <Menu className="h-5 w-5" aria-hidden="true" />}
          </button>
        </div>
      </div>

      {/* Mobile Compact Menu */}
      {mobileOpen && (
        <nav
          id="mobile-nav-menu"
          aria-label="Mobile navigation"
          className="lg:hidden border-t border-white/10 bg-[#0B0E0D] px-4 py-3 space-y-2"
        >
          <div className="grid grid-cols-2 gap-2">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-current={active ? "page" : undefined}
                  onClick={() => {
                    onNavigate(item.id);
                    setMobileOpen(false);
                  }}
                  className={`flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm font-medium focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                    active
                      ? "bg-[#B7FF3C] text-[#050606] font-semibold"
                      : "bg-[#111613] text-[#A6AEA9] hover:text-white"
                  }`}
                >
                  <Icon className="h-4 w-4" aria-hidden="true" />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </div>
          <div className="flex items-center justify-between pt-2 border-t border-white/10 text-xs">
            <span className="text-[#A6AEA9]">Source Mode:</span>
            <div className="flex gap-1" role="group" aria-label="Mobile source mode">
              {(["auto", "demo", "live"] as ModePreference[]).map((m) => (
                <button
                  key={m}
                  type="button"
                  aria-pressed={modePreference === m}
                  onClick={() => onModeChange(m)}
                  className={`rounded px-2.5 py-1 capitalize focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                    modePreference === m ? "bg-[#B7FF3C] text-[#050606] font-semibold" : "bg-white/5 text-[#A6AEA9]"
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>
          </div>
        </nav>
      )}
    </header>
  );
}
