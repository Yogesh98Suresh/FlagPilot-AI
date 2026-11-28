import { useEffect, useState } from "react";
import { MotionConfig, AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { apiClient } from "./api/client";
import { TopNav, type NavTab } from "./components/TopNav";
import { PixelBackdropClusters } from "./components/PixelMotifs";
import { OverviewPage } from "./pages/OverviewPage";
import { ExperimentsPage } from "./pages/ExperimentsPage";
import { FeaturesPage } from "./pages/FeaturesPage";
import { InvestigationWorkspacePage } from "./pages/InvestigationWorkspacePage";
import { HistoryPage } from "./pages/HistoryPage";
import { SettingsPage } from "./pages/SettingsPage";
import type {
  ConnectionTestResponse,
  ExperimentSummary,
  InvestigationResponse,
  ModePreference,
  OverviewResponse,
} from "./types";
import { useOrganizationRole } from "./components/AuthGate";

export function App() {
  const organizationRole = useOrganizationRole();
  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const [modePreference, setModePreference] = useState<ModePreference>("auto");
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [overviewError, setOverviewError] = useState<string | null>(null);
  const [connection, setConnection] = useState<ConnectionTestResponse | null>(null);
  const [experiments, setExperiments] = useState<ExperimentSummary[]>([]);
  const [activeInvestigation, setActiveInvestigation] = useState<InvestigationResponse | null>(null);
  const [investigatingId, setInvestigatingId] = useState<string | null>(null);
  const [workspaceLoading, setWorkspaceLoading] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const prefersReduced = useReducedMotion();

  const refreshOverviewAndCatalog = async (mode = modePreference) => {
    setOverviewLoading(true);
    setOverviewError(null);
    try {
      const ov = await apiClient.getOverview(mode);
      setOverview(ov);
      setConnection(ov.connection_status);

      if (ov.connection_status.connected) {
        const expRes = await apiClient.listExperiments(mode);
        setExperiments(expRes.experiments);
      } else {
        setExperiments([]);
      }
    } catch (err) {
      setOverviewError(err instanceof Error ? err.message : "Failed to connect to FlagPilot backend.");
    } finally {
      setOverviewLoading(false);
    }
  };

  useEffect(() => {
    refreshOverviewAndCatalog(modePreference);
  }, [modePreference]);

  useEffect(() => {
    const refresh = () => {
      setActiveTab("overview");
      setActiveInvestigation(null);
      setExperiments([]);
      setConnection(null);
      void refreshOverviewAndCatalog(modePreference);
    };
    window.addEventListener("flagpilot-organization-change", refresh);
    return () => window.removeEventListener("flagpilot-organization-change", refresh);
  }, [modePreference]);

  const handleStartInvestigation = async (experimentId: string, environmentKey?: string) => {
    setInvestigatingId(experimentId);
    setWorkspaceLoading(true);
    setActionError(null);
    setActiveTab("investigations");
    try {
      const result = await apiClient.createInvestigation(
        experimentId,
        modePreference,
        environmentKey,
        true
      );
      setActiveInvestigation(result);
      await refreshOverviewAndCatalog(modePreference);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Investigation failed.");
    } finally {
      setInvestigatingId(null);
      setWorkspaceLoading(false);
    }
  };

  const handleOpenInvestigation = async (investigationId: string) => {
    setWorkspaceLoading(true);
    setActionError(null);
    setActiveTab("investigations");
    try {
      const inv = await apiClient.getInvestigation(investigationId);
      setActiveInvestigation(inv);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Unable to open investigation.");
    } finally {
      setWorkspaceLoading(false);
    }
  };

  return (
    <MotionConfig reducedMotion="user">
      <div className="relative min-h-screen bg-[#050606] text-white pixel-grid-bg flex flex-col overflow-x-hidden">
        {/* Subtle layered ambient illumination & pixel accents */}
        <div
          className="pointer-events-none fixed inset-0 overflow-hidden z-0"
          aria-hidden="true"
        >
          <div className="ambient-orb absolute -top-44 left-[12%] h-[420px] w-[520px] rounded-full bg-[#B7FF3C]/[0.07] blur-[150px]" />
          <div className="ambient-orb-delayed absolute top-[35%] right-[6%] h-[360px] w-[420px] rounded-full bg-[#8DDB27]/[0.05] blur-[160px]" />
          <div className="ambient-orb absolute -bottom-32 left-[35%] h-[340px] w-[460px] rounded-full bg-[#FF786E]/[0.045] blur-[160px]" />
          <div className="absolute inset-x-0 top-16 h-px bg-gradient-to-r from-transparent via-[#B7FF3C]/20 to-transparent" />
        </div>
        <PixelBackdropClusters />

        <TopNav
          activeTab={activeTab}
          onNavigate={setActiveTab}
          connection={connection}
          modePreference={modePreference}
          onModeChange={setModePreference}
        />

        <main className="relative z-10 mx-auto w-full max-w-[1840px] flex-1 px-4 py-6 sm:px-5 lg:px-7 xl:px-8">
          {actionError && (
            <div className="mb-5 rounded-xl border border-[#FF786E]/45 bg-[#FF786E]/12 px-4 py-3 text-sm text-[#FF786E] flex items-center justify-between gap-4">
              <span>{actionError}</span>
              <button
                type="button"
                onClick={() => setActionError(null)}
                className="text-xs underline cursor-pointer"
              >
                Dismiss
              </button>
            </div>
          )}

          <AnimatePresence mode="wait">
            <motion.div
              key={activeTab}
              initial={prefersReduced ? false : { opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={prefersReduced ? undefined : { opacity: 0, y: -6 }}
              transition={{ duration: 0.2 }}
            >
              {activeTab === "overview" && (
                <OverviewPage
                  overview={overview}
                  loading={overviewLoading}
                  error={overviewError}
                  onRefresh={() => refreshOverviewAndCatalog(modePreference)}
                  onNavigate={setActiveTab}
                  onOpenInvestigation={handleOpenInvestigation}
                />
              )}

              {activeTab === "experiments" && (
                <ExperimentsPage
                  modePreference={modePreference}
                  onStartInvestigation={handleStartInvestigation}
                  investigatingId={investigatingId}
                />
              )}

              {activeTab === "features" && (
                <FeaturesPage
                  modePreference={modePreference}
                  onOpenSettings={() => setActiveTab("settings")}
                  onModeChange={setModePreference}
                  canDecide={organizationRole === "owner" || organizationRole === "admin"}
                />
              )}

              {activeTab === "investigations" && (
                <InvestigationWorkspacePage
                  investigation={activeInvestigation}
                  experiments={experiments}
                  modePreference={modePreference}
                  loading={workspaceLoading}
                  onRunInvestigation={handleStartInvestigation}
                  onInvestigationUpdated={(updated) => {
                    setActiveInvestigation(updated);
                    refreshOverviewAndCatalog(modePreference);
                  }}
                  canDecide={organizationRole === "owner" || organizationRole === "admin"}
                />
              )}

              {activeTab === "history" && (
                <HistoryPage onOpenInvestigation={handleOpenInvestigation} />
              )}

              {activeTab === "settings" && (
                <SettingsPage
                  modePreference={modePreference}
                  onModeChange={setModePreference}
                  onConnectionTested={(conn) => setConnection(conn)}
                  organizationRole={organizationRole}
                />
              )}
            </motion.div>
          </AnimatePresence>
        </main>

        <footer className="relative z-10 border-t border-white/8 bg-[#050606]/90 px-4 py-4 sm:px-5 lg:px-7 xl:px-8">
          <div className="mx-auto flex w-full max-w-[1840px] flex-col sm:flex-row items-center justify-between gap-2 text-xs text-[#A6AEA9]">
            <span>FlagPilot AI • Evidence-Backed Flagsmith Experiment Investigation Platform</span>
            <span className="font-mono text-[11px] text-white/50">Deterministic Verification + Human-Gated Actions</span>
          </div>
        </footer>
      </div>
    </MotionConfig>
  );
}

export default App;
