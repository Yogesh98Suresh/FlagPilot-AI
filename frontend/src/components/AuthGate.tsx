import { createContext, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Auth0Provider, useAuth0 } from "@auth0/auth0-react";
import { LogIn, LogOut, ShieldAlert, Building2 } from "lucide-react";
import { apiClient, configureApiAuth, selectApiOrganization } from "../api/client";
import { PixelLogoMark } from "./PixelMotifs";

const domain = (import.meta.env.VITE_AUTH0_DOMAIN as string | undefined)?.trim();
const clientId = (import.meta.env.VITE_AUTH0_CLIENT_ID as string | undefined)?.trim();
const audience = (import.meta.env.VITE_AUTH0_AUDIENCE as string | undefined)?.trim();
const databaseConnection = (import.meta.env.VITE_AUTH0_DATABASE_CONNECTION as string | undefined)?.trim();
const googleConnection = (import.meta.env.VITE_AUTH0_GOOGLE_CONNECTION as string | undefined)?.trim();

export type Organization = {
  id: string;
  slug: string;
  name: string;
  role: "owner" | "admin" | "member";
  membership_id: string;
};

export interface AuthSession {
  role: "owner" | "admin" | "member";
  user: { name?: string; email?: string; sub?: string; picture?: string } | undefined;
  organizations: Organization[];
  selectedOrgId: string;
  selectOrg: (id: string) => void;
  logout: () => Promise<void>;
}

const RoleContext = createContext<"owner" | "admin" | "member">("member");
export const useOrganizationRole = () => useContext(RoleContext);

const AuthSessionContext = createContext<AuthSession | null>(null);
export const useAuthSession = () => useContext(AuthSessionContext);

function SetupRequired() {
  return (
    <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6">
      <section className="max-w-xl rounded-2xl border border-white/10 bg-[#0B0E0D] p-8 shadow-2xl">
        <div className="flex items-center gap-3">
          <PixelLogoMark size={32} />
          <h1 className="text-xl font-semibold text-white">Auth0 Setup Required</h1>
        </div>
        <p className="mt-4 text-sm text-[#A6AEA9] leading-relaxed">
          Configure <code className="text-[#B7FF3C]">VITE_AUTH0_DOMAIN</code>,{" "}
          <code className="text-[#B7FF3C]">VITE_AUTH0_CLIENT_ID</code>, and{" "}
          <code className="text-[#B7FF3C]">VITE_AUTH0_AUDIENCE</code> in your runtime configuration.
          Then configure the matching API identifier, Allowed Callback URLs, and Allowed Web Origins in your Auth0 dashboard.
        </p>
        <div className="mt-5 rounded-lg border border-white/10 bg-black/40 p-4 text-xs font-mono text-[#A6AEA9]">
          <div>VITE_AUTH0_DOMAIN={domain || "<unset>"}</div>
          <div>VITE_AUTH0_CLIENT_ID={clientId || "<unset>"}</div>
          <div>VITE_AUTH0_AUDIENCE={audience || "<unset>"}</div>
        </div>
      </section>
    </div>
  );
}

function Login() {
  const { loginWithRedirect } = useAuth0();
  const [inProgress, setInProgress] = useState(false);

  const login = async (connection?: string) => {
    setInProgress(true);
    try {
      await loginWithRedirect({
        authorizationParams: connection ? { connection } : {},
      });
    } catch {
      setInProgress(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#050606] text-white flex flex-col items-center justify-center p-6 relative overflow-hidden">
      {/* Ambient background blur */}
      <div className="pointer-events-none absolute -top-40 left-1/3 h-96 w-96 rounded-full bg-[#B7FF3C]/10 blur-[140px]" />
      <div className="pointer-events-none absolute -bottom-40 right-1/4 h-96 w-96 rounded-full bg-[#8DDB27]/05 blur-[140px]" />

      <section className="w-full max-w-md rounded-2xl border border-white/10 bg-[#0B0E0D]/95 backdrop-blur-xl p-8 shadow-2xl z-10">
        <div className="flex items-center gap-3">
          <PixelLogoMark size={40} />
          <div>
            <span className="font-display text-xl font-bold text-white tracking-tight">
              FlagPilot AI
            </span>
            <p className="text-xs text-[#A6AEA9]">Evidence-Backed Feature Flag Intelligence</p>
          </div>
        </div>

        <div className="mt-6 border-t border-white/10 pt-6">
          <h1 className="text-xl font-semibold text-white">Sign in to your account</h1>
          <p className="mt-2 text-xs text-[#A6AEA9] leading-relaxed">
            Authentication is secured via Auth0 with PKCE and RS256 token verification. FlagPilot never sees or stores your password.
          </p>

          <div className="mt-6 space-y-3">
            <button
              type="button"
              disabled={inProgress}
              className="w-full flex items-center justify-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-3 font-semibold text-[#050606] transition-all hover:bg-[#a5f02e] hover:shadow-[0_0_20px_-4px_rgba(183,255,60,0.6)] disabled:opacity-50 cursor-pointer"
              onClick={() => login(databaseConnection)}
            >
              <LogIn className="h-4 w-4" />
              <span>Continue with Email</span>
            </button>

            <button
              type="button"
              disabled={inProgress}
              className="w-full flex items-center justify-center gap-2 rounded-xl border border-white/15 bg-white/5 px-4 py-3 font-semibold text-white transition-all hover:bg-white/10 hover:border-white/30 disabled:opacity-50 cursor-pointer"
              onClick={() => login(googleConnection)}
            >
              <span>Continue with Google</span>
            </button>

            {!databaseConnection && !googleConnection && (
              <button
                type="button"
                disabled={inProgress}
                className="w-full rounded-xl border border-white/10 bg-transparent px-4 py-2.5 text-xs text-[#A6AEA9] hover:text-white transition-colors cursor-pointer"
                onClick={() => login()}
              >
                Use Auth0 Universal Login
              </button>
            )}
          </div>

          <p className="mt-5 text-center text-[11px] text-[#A6AEA9]/80">
            Protected workspace • Multi-tenant organization isolation enforced
          </p>
        </div>
      </section>
    </div>
  );
}

function OrganizationRequired({
  sub,
  onLogout,
}: {
  sub: string;
  onLogout: () => Promise<void>;
}) {
  const [copied, setCopied] = useState(false);

  const copySub = () => {
    navigator.clipboard.writeText(sub);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6">
      <section className="max-w-xl rounded-2xl border border-amber-400/30 bg-[#0B0E0D] p-8 shadow-2xl">
        <div className="flex items-center gap-3 text-amber-300">
          <ShieldAlert className="h-6 w-6" />
          <h1 className="text-xl font-semibold text-white">Organization Access Required</h1>
        </div>
        <p className="mt-3 text-sm text-[#A6AEA9] leading-relaxed">
          Your account is successfully authenticated, but has no active FlagPilot organization membership.
          Ask your organization Owner to add your account, or provide your verified Auth0 subject to the system administrator:
        </p>

        <div className="mt-4 flex items-center gap-2 rounded-lg border border-white/15 bg-black/60 p-3">
          <code className="flex-1 break-all font-mono text-xs text-[#B7FF3C]">{sub}</code>
          <button
            type="button"
            onClick={copySub}
            className="rounded border border-white/20 bg-white/5 px-2.5 py-1 text-xs text-white hover:bg-white/10"
          >
            {copied ? "Copied!" : "Copy"}
          </button>
        </div>

        <p className="mt-3 text-xs text-[#A6AEA9]">
          Operator bootstrap command:
          <code className="mt-1 block rounded bg-black/40 p-2 font-mono text-[11px] text-white/80">
            python -m app.cli bootstrap-owner --subject &quot;{sub}&quot; --organization local-development
          </code>
        </p>

        <div className="mt-6 flex justify-end">
          <button
            type="button"
            onClick={() => void onLogout()}
            className="inline-flex items-center gap-2 rounded-lg border border-white/20 px-4 py-2 text-sm text-white hover:bg-white/10 transition-colors"
          >
            <LogOut className="h-4 w-4" />
            <span>Sign out</span>
          </button>
        </div>
      </section>
    </div>
  );
}

function Authenticated({ children }: { children: ReactNode }) {
  const auth = useAuth0();
  const [organizations, setOrganizations] = useState<Organization[] | null>(null);
  const [selected, setSelected] = useState("");
  const [failure, setFailure] = useState("");
  const [sessionExpired, setSessionExpired] = useState(false);

  const getToken = auth.getAccessTokenSilently;
  const tokenProvider = useMemo(
    () => async () => {
      const token = await getToken({ authorizationParams: { audience } });
      if (!token) throw new Error("Auth0 did not return an API access token.");
      return token;
    },
    [getToken]
  );

  const handleLogout = async () => {
    try {
      await apiClient.logout();
    } finally {
      auth.logout({ logoutParams: { returnTo: window.location.origin } });
    }
  };

  const handleSelectOrg = (id: string) => {
    setSelected(id);
    selectApiOrganization(id);
    window.dispatchEvent(new Event("flagpilot-organization-change"));
  };

  useEffect(() => {
    if (!auth.isAuthenticated) return;
    configureApiAuth(tokenProvider, null);
    void (async () => {
      try {
        await apiClient.getCurrentUser();
        const memberships = await apiClient.listOrganizations();
        setOrganizations(memberships);
        if (memberships.length === 1) {
          setSelected(memberships[0].id);
          selectApiOrganization(memberships[0].id);
        }
      } catch {
        setFailure("Your session has expired or the API is unavailable. Sign in again to continue.");
      }
    })();
    return () => {
      configureApiAuth(null, null);
      selectApiOrganization(null);
    };
  }, [auth.isAuthenticated, tokenProvider]);

  useEffect(() => {
    const expire = () => setSessionExpired(true);
    window.addEventListener("flagpilot-session-expired", expire);
    return () => window.removeEventListener("flagpilot-session-expired", expire);
  }, []);

  if (auth.isLoading || (auth.isAuthenticated && organizations === null && !failure)) {
    return (
      <div className="min-h-screen bg-[#050606] text-white flex flex-col items-center justify-center gap-3">
        <PixelLogoMark size={36} />
        <p className="text-sm text-[#A6AEA9] animate-pulse">Loading secure session…</p>
      </div>
    );
  }

  if (auth.error && !auth.isAuthenticated) {
    return (
      <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6">
        <section className="max-w-lg rounded-2xl border border-[#FF786E]/40 bg-[#0B0E0D] p-8">
          <h1 className="text-xl font-semibold text-[#FF786E]">Sign-in could not complete</h1>
          <p className="mt-3 text-sm text-[#A6AEA9]">
            Check that the selected connection is enabled for this Auth0 application, then try again.
          </p>
          <button
            type="button"
            className="mt-5 rounded-lg bg-[#B7FF3C] px-4 py-2 font-semibold text-[#050606]"
            onClick={() => auth.loginWithRedirect()}
          >
            Try again
          </button>
        </section>
      </div>
    );
  }

  if (!auth.isAuthenticated) return <Login />;

  if (sessionExpired) {
    return (
      <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6">
        <section className="max-w-md rounded-2xl border border-amber-400/30 bg-[#0B0E0D] p-8 text-center">
          <ShieldAlert className="h-8 w-8 text-amber-300 mx-auto" />
          <h1 className="mt-3 text-xl font-semibold text-white">Session Expired</h1>
          <p className="mt-2 text-sm text-[#A6AEA9]">
            Your secure API session has ended or was invalidated. Sign in again to refresh your session.
          </p>
          <button
            type="button"
            className="mt-5 w-full rounded-xl bg-[#B7FF3C] px-4 py-2.5 font-semibold text-[#050606] cursor-pointer"
            onClick={() => auth.loginWithRedirect()}
          >
            Sign in again
          </button>
        </section>
      </div>
    );
  }

  if (failure) {
    return (
      <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6">
        <section className="max-w-md rounded-2xl border border-white/10 bg-[#0B0E0D] p-8 text-center">
          <p className="text-sm text-[#A6AEA9]">{failure}</p>
          <button
            type="button"
            className="mt-5 rounded-xl border border-white/20 px-4 py-2 text-sm text-white hover:bg-white/10"
            onClick={() => auth.loginWithRedirect()}
          >
            Sign in again
          </button>
        </section>
      </div>
    );
  }

  if (!organizations?.length) {
    return <OrganizationRequired sub={auth.user?.sub || ""} onLogout={handleLogout} />;
  }

  if (organizations.length > 1 && !selected) {
    return (
      <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6">
        <section className="w-full max-w-md rounded-2xl border border-white/10 bg-[#0B0E0D] p-8 shadow-2xl">
          <div className="flex items-center gap-3">
            <Building2 className="h-6 w-6 text-[#B7FF3C]" />
            <h1 className="text-xl font-semibold">Choose an organization</h1>
          </div>
          <p className="mt-2 text-xs text-[#A6AEA9]">Select the workspace you want to access:</p>
          <div className="mt-4 grid gap-2">
            {organizations.map((org) => (
              <button
                key={org.id}
                type="button"
                className="flex items-center justify-between rounded-xl border border-white/15 bg-white/5 px-4 py-3 text-left hover:border-[#B7FF3C]/50 hover:bg-white/10 transition-colors cursor-pointer"
                onClick={() => handleSelectOrg(org.id)}
              >
                <span className="font-medium text-white">{org.name}</span>
                <span className="rounded-md border border-white/10 bg-black/40 px-2 py-0.5 font-mono text-[11px] uppercase text-[#A6AEA9]">
                  {org.role}
                </span>
              </button>
            ))}
          </div>
        </section>
      </div>
    );
  }

  const currentOrg = organizations.find((org) => org.id === selected) || organizations[0];
  const role = currentOrg?.role || "member";

  const authSessionValue: AuthSession = {
    role,
    user: auth.user
      ? {
          name: auth.user.name,
          email: auth.user.email,
          sub: auth.user.sub,
          picture: auth.user.picture,
        }
      : undefined,
    organizations,
    selectedOrgId: selected,
    selectOrg: handleSelectOrg,
    logout: handleLogout,
  };

  return (
    <AuthSessionContext.Provider value={authSessionValue}>
      <RoleContext.Provider value={role}>
        {children}
      </RoleContext.Provider>
    </AuthSessionContext.Provider>
  );
}

export function AuthGate({ children }: { children: ReactNode }) {
  if (!domain || !clientId || !audience) return <SetupRequired />;
  return (
    <Auth0Provider
      domain={domain}
      clientId={clientId}
      authorizationParams={{ redirect_uri: window.location.origin, audience }}
      cacheLocation="memory"
      useRefreshTokens
    >
      <Authenticated>{children}</Authenticated>
    </Auth0Provider>
  );
}
