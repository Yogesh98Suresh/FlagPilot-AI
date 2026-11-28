import { useEffect, useState } from "react";
import { Bot, CheckCircle2, KeyRound, RefreshCw, Shield, Wifi, XCircle } from "lucide-react";
import { apiClient } from "../api/client";
import { DepthCard } from "../components/DepthCard";
import { LoadingSkeleton } from "../components/LoadingSkeleton";
import type { AIModelsResponse, ConnectionTestResponse, ModePreference, PublicSettingsStatus } from "../types";

interface SettingsPageProps {
  modePreference: ModePreference;
  onModeChange: (mode: ModePreference) => void;
  onConnectionTested: (conn: ConnectionTestResponse) => void;
  organizationRole?: "owner" | "admin" | "member";
}

export function SettingsPage({
  modePreference,
  onModeChange,
  onConnectionTested,
  organizationRole = "member",
}: SettingsPageProps) {
  const [settings, setSettings] = useState<PublicSettingsStatus | null>(null);
  const [connResult, setConnResult] = useState<ConnectionTestResponse | null>(null);
  const [aiModels, setAiModels] = useState<AIModelsResponse | null>(null);
  const [discoveringModels, setDiscoveringModels] = useState(false);
  const [testing, setTesting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [members, setMembers] = useState<Array<{ id: string; auth0_sub: string; email: string | null; display_name: string | null; role: "owner" | "admin" | "member"; status: "active" | "disabled" }> | null>(null);
  const [memberSubject, setMemberSubject] = useState("");
  const [newMemberRole, setNewMemberRole] = useState<"owner" | "admin" | "member">("member");
  const [memberMessage, setMemberMessage] = useState("");
  const canManageMembers = organizationRole === "owner" || organizationRole === "admin";

  const loadMembers = async () => {
    if (!canManageMembers) return;
    try { setMembers(await apiClient.listOrganizationMembers()); }
    catch (error) { setMemberMessage(error instanceof Error ? error.message : "Unable to load members."); }
  };

  const loadAll = async () => {
    setLoading(true);
    try {
      const [s, c] = await Promise.all([
        apiClient.getSettings(),
        apiClient.testConnection(modePreference),
      ]);
      setSettings(s);
      setConnResult(c);
      onConnectionTested(c);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, [modePreference]);

  useEffect(() => {
    void loadMembers();
    window.addEventListener("flagpilot-organization-change", loadMembers);
    return () => window.removeEventListener("flagpilot-organization-change", loadMembers);
  }, [organizationRole]);

  const addMember = async () => {
    const subject = memberSubject.trim();
    if (!subject) return;
    try {
      await apiClient.addOrganizationMember(subject, organizationRole === "owner" ? newMemberRole : "member");
      setMemberSubject(""); setNewMemberRole("member"); setMemberMessage("Membership added."); await loadMembers();
    } catch (error) { setMemberMessage(error instanceof Error ? error.message : "Unable to add membership."); }
  };

  const updateMember = async (id: string, patch: { role?: "owner" | "admin" | "member"; status?: "active" | "disabled" }) => {
    try { await apiClient.updateOrganizationMember(id, patch); setMemberMessage("Membership updated."); await loadMembers(); }
    catch (error) { setMemberMessage(error instanceof Error ? error.message : "Unable to update membership."); }
  };

  const handleTest = async (testMode: ModePreference) => {
    setTesting(true);
    try {
      const c = await apiClient.testConnection(testMode);
      setConnResult(c);
      onConnectionTested(c);
    } finally {
      setTesting(false);
    }
  };

  const handleDiscoverModels = async () => {
    setDiscoveringModels(true);
    try {
      const res = await apiClient.getAIModels(true);
      setAiModels(res);
    } finally {
      setDiscoveringModels(false);
    }
  };

  if (loading && !settings) {
    return <LoadingSkeleton rows={3} />;
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-3xl sm:text-4xl font-bold text-white tracking-[-0.025em]">
          Configuration & Integrations
        </h1>
        <p className="text-sm text-[#A6AEA9] mt-1">
          Backend-only credential verification. API tokens and LLM keys are never exposed to the browser.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Flagsmith Connection */}
        <DepthCard variant={connResult?.connected ? "lime" : "coral"} className="space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <Wifi className="h-5 w-5 text-[#B7FF3C]" />
              <h2 className="font-display text-lg font-semibold text-white">Flagsmith Management API</h2>
            </div>
            {connResult?.connected ? (
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#B7FF3C]">
                <CheckCircle2 className="h-4 w-4" />
                {connResult.status.replace("_", " ")}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#FF786E]">
                <XCircle className="h-4 w-4" />
                {connResult?.status.replace("_", " ") || "unavailable"}
              </span>
            )}
          </div>

          {settings && (
            <div className="space-y-2 rounded-xl border border-white/10 bg-[#050606]/70 p-4 text-xs">
              <div className="flex justify-between">
                <span className="text-[#A6AEA9]">API Base URL</span>
                <span className="font-mono text-white">{settings.flagsmith.api_url}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#A6AEA9]">Organisation API Token</span>
                <span className={`font-mono ${settings.flagsmith.token_configured ? "text-[#B7FF3C]" : "text-[#FF786E]"}`}>
                  {settings.flagsmith.token_configured ? "Configured (hidden)" : "Not configured"}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#A6AEA9]">Environment API Key</span>
                <span className="font-mono text-white">
                  {settings.flagsmith.environment_api_key_configured ? "Configured (hidden)" : "Auto-discover / Demo"}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#A6AEA9]">Project ID</span>
                <span className="font-mono text-white">{settings.flagsmith.project_id || "Not set"}</span>
              </div>
            </div>
          )}

          {connResult && (
            <p className="text-xs text-[#A6AEA9]">{connResult.message}</p>
          )}

          <div className="flex flex-wrap gap-2.5 pt-2">
            <button
              type="button"
              disabled={testing}
              onClick={() => handleTest("live")}
              className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] disabled:opacity-50 cursor-pointer"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${testing ? "animate-spin" : ""}`} />
              Test Live Flagsmith
            </button>
            <button
              type="button"
              disabled={testing}
              onClick={() => handleTest("demo")}
              className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-[#050606] px-4 py-2 text-xs font-medium text-white hover:border-[#B7FF3C]/40 cursor-pointer"
            >
              Verify Demo Sandbox
            </button>
          </div>
        </DepthCard>

        {/* AI Provider & Guardrails */}
        <div className="space-y-6">
          <DepthCard className="space-y-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <Bot className="h-5 w-5 text-[#B7FF3C]" />
                <h2 className="font-display text-lg font-semibold text-white">AI Explanation Provider</h2>
              </div>
              {settings && (
                <span
                  className={`rounded-md border px-2 py-0.5 font-mono text-[11px] ${
                    settings.ai.current_status === "operational"
                      ? "border-[#B7FF3C]/35 bg-[#B7FF3C]/10 text-[#B7FF3C]"
                      : settings.ai.deterministic_fallback_active
                      ? "border-amber-400/35 bg-amber-400/10 text-amber-300"
                      : "border-white/15 bg-white/5 text-[#A6AEA9]"
                  }`}
                >
                  {(settings.ai.current_status || "unknown").replace(/_/g, " ")}
                </span>
              )}
            </div>
            {settings && (
              <div className="space-y-2 rounded-xl border border-white/10 bg-[#050606]/70 p-4 text-xs">
                <div className="flex justify-between gap-4">
                  <span className="text-[#A6AEA9]">Provider</span>
                  <span className="font-mono text-white capitalize">{settings.ai.provider}</span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-[#A6AEA9]">Configured Primary Model</span>
                  <span className="font-mono text-white">{settings.ai.model}</span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-[#A6AEA9]">API Credentials</span>
                  <span className={`font-mono ${settings.ai.credentials_configured ? "text-[#B7FF3C]" : "text-amber-300"}`}>
                    {settings.ai.credentials_configured ? "Configured (hidden)" : "Not configured"}
                  </span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-[#A6AEA9]">Automatic Model Fallback</span>
                  <span className={`font-mono ${settings.ai.auto_fallback_enabled ? "text-[#B7FF3C]" : "text-[#A6AEA9]"}`}>
                    {settings.ai.auto_fallback_enabled ? "Enabled" : "Disabled"}
                  </span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-[#A6AEA9]">Last Successful Model</span>
                  <span className="font-mono text-white">
                    {settings.ai.last_successful_model || "None recorded yet"}
                  </span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-[#A6AEA9]">Deterministic Fallback Active</span>
                  <span className={`font-mono ${settings.ai.deterministic_fallback_active ? "text-amber-300" : "text-[#B7FF3C]"}`}>
                    {settings.ai.deterministic_fallback_active ? "Yes" : "No"}
                  </span>
                </div>
              </div>
            )}

            {settings?.ai.provider === "gemini" && (
              <div className="space-y-2.5">
                <button
                  type="button"
                  disabled={discoveringModels || !settings.ai.credentials_configured}
                  onClick={handleDiscoverModels}
                  className="inline-flex items-center gap-2 rounded-xl border border-white/15 bg-[#050606] px-3.5 py-2 text-xs font-medium text-white hover:border-[#B7FF3C]/40 disabled:opacity-50 cursor-pointer"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${discoveringModels ? "animate-spin text-[#B7FF3C]" : ""}`} />
                  Discover Compatible Gemini Models
                </button>

                {aiModels && (
                  <div className="rounded-xl border border-white/10 bg-[#050606]/70 p-3 text-xs space-y-1.5">
                    {aiModels.error_message && (
                      <p className="text-amber-300 font-mono">{aiModels.error_message}</p>
                    )}
                    {aiModels.models.length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {aiModels.models.map((m) => (
                          <span
                            key={m.name}
                            className="rounded-md border border-[#B7FF3C]/25 bg-[#B7FF3C]/10 px-2 py-0.5 font-mono text-[11px] text-[#B7FF3C]"
                          >
                            {m.name} ({m.tier})
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            <p className="text-xs text-[#A6AEA9]">
              Deterministic statistical checks always remain the source of truth even if no LLM API key is configured.
            </p>
          </DepthCard>

          <DepthCard className="space-y-4">
            <div className="flex items-center gap-2.5">
              <Shield className="h-5 w-5 text-[#B7FF3C]" />
              <h2 className="font-display text-lg font-semibold text-white">Safety Guardrails & Mode</h2>
            </div>

            {settings && (
              <div className="space-y-2 rounded-xl border border-white/10 bg-[#050606]/70 p-4 text-xs">
                <div className="flex justify-between">
                  <span className="text-[#A6AEA9]">Live Flagsmith Write Operations</span>
                  <span className={`font-mono ${settings.allow_flagsmith_writes ? "text-[#B7FF3C]" : "text-amber-300"}`}>
                    {settings.allow_flagsmith_writes ? "Enabled (requires human approval)" : "Disabled (proposal/approval only)"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#A6AEA9]">Demo Sandbox Mode</span>
                  <span className="font-mono text-white">{settings.demo_mode_enabled ? "Enabled" : "Disabled"}</span>
                </div>
              </div>
            )}

            <div className="flex items-center justify-between pt-1">
              <div className="flex items-center gap-2 text-xs text-[#A6AEA9]">
                <KeyRound className="h-4 w-4" />
                <span>Preferred Investigation Mode:</span>
              </div>
              <div className="flex gap-1.5">
                {(["auto", "demo", "live"] as ModePreference[]).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => onModeChange(m)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium capitalize cursor-pointer ${
                      modePreference === m
                        ? "bg-[#B7FF3C] text-[#050606] font-semibold"
                        : "bg-[#050606] text-[#A6AEA9] border border-white/10"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>
          </DepthCard>

          {settings?.security && (
            <DepthCard className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-display text-lg font-semibold text-white">
                  Auth &amp; Tenancy Readiness
                </h2>
                <span className="rounded-md border border-amber-400/35 bg-amber-400/10 px-2 py-0.5 font-mono text-[11px] text-amber-300">
                  {settings.security.production_ready ? "Ready" : settings.security.authentication_configured ? "Deployment Review Required" : "Setup Required"}
                </span>
              </div>
              <div className="space-y-2 rounded-xl border border-white/10 bg-[#050606]/70 p-4 text-xs">
                <div className="flex justify-between gap-4">
                  <span className="text-[#A6AEA9]">Authentication</span>
                  <span className="font-mono text-amber-300">
                    {settings.security.authentication_configured ? "Configured" : "Not configured"}
                  </span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-[#A6AEA9]">RBAC / Tenant Isolation</span>
                  <span className="font-mono text-amber-300">
                    {settings.security.tenant_isolation_enabled ? "Enforced" : "Single-workspace (not enforced)"}
                  </span>
                </div>
                <div className="flex justify-between gap-4">
                  <span className="text-[#A6AEA9]">Database Backend</span>
                  <span className="font-mono text-white uppercase">{settings.security.database_backend}</span>
                </div>
              </div>
              {settings.security.warnings.length > 0 && (
                <ul className="list-disc pl-4 space-y-1 text-xs text-[#A6AEA9]">
                  {settings.security.warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              )}
            </DepthCard>
          )}
        </div>
      </div>
      {canManageMembers && (
        <DepthCard className="space-y-4 p-5">
          <div><h2 className="font-display text-lg font-semibold text-white">Organization Members</h2><p className="mt-1 text-xs text-[#A6AEA9]">Add an existing FlagPilot user by Auth0 subject. Users must sign in once first; no invitation email is sent.</p></div>
          <div className="flex flex-col gap-2 sm:flex-row"><input aria-label="Auth0 subject" value={memberSubject} onChange={(event) => setMemberSubject(event.target.value)} placeholder="auth0|…" className="min-w-0 flex-1 rounded-lg border border-white/15 bg-[#050606] px-3 py-2 text-sm text-white"/>{organizationRole === "owner" && <select aria-label="New member role" value={newMemberRole} onChange={(event) => setNewMemberRole(event.target.value as "owner" | "admin" | "member")} className="rounded-lg border border-white/15 bg-[#050606] px-3 py-2 text-sm text-white"><option value="member">Member</option><option value="admin">Admin</option><option value="owner">Owner</option></select>}<button type="button" onClick={addMember} className="rounded-lg bg-[#B7FF3C] px-4 py-2 text-sm font-semibold text-[#050606]">Add Member</button></div>
          {memberMessage && <p role="status" className="text-xs text-[#A6AEA9]">{memberMessage}</p>}
          <div className="divide-y divide-white/10">{(members || []).map((member) => <div key={member.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between"><div className="min-w-0"><div className="text-sm text-white">{member.display_name || member.email || member.auth0_sub}</div><div className="break-all font-mono text-[11px] text-[#A6AEA9]">{member.auth0_sub} · {member.status}</div></div><div className="flex gap-2"><select aria-label={`Role for ${member.auth0_sub}`} value={member.role} disabled={organizationRole === "admin" && member.role !== "member"} onChange={(event) => void updateMember(member.id, { role: event.target.value as "owner" | "admin" | "member" })} className="rounded border border-white/15 bg-[#050606] px-2 py-1 text-xs text-white">{(organizationRole === "owner" ? ["member", "admin", "owner"] : ["member"]).map((role) => <option key={role} value={role}>{role}</option>)}</select><button type="button" disabled={organizationRole === "admin" && member.role !== "member"} onClick={() => void updateMember(member.id, { status: member.status === "active" ? "disabled" : "active" })} className="rounded border border-white/15 px-2 py-1 text-xs text-white disabled:opacity-40">{member.status === "active" ? "Disable" : "Enable"}</button></div></div>)}</div>
        </DepthCard>
      )}
    </div>
  );
}
