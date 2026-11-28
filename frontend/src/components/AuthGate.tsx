import { createContext, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Auth0Provider, useAuth0 } from "@auth0/auth0-react";
import { apiClient, configureApiAuth, selectApiOrganization } from "../api/client";

const domain = (import.meta.env.VITE_AUTH0_DOMAIN as string | undefined)?.trim();
const clientId = (import.meta.env.VITE_AUTH0_CLIENT_ID as string | undefined)?.trim();
const audience = (import.meta.env.VITE_AUTH0_AUDIENCE as string | undefined)?.trim();
const databaseConnection = (import.meta.env.VITE_AUTH0_DATABASE_CONNECTION as string | undefined)?.trim();
const googleConnection = (import.meta.env.VITE_AUTH0_GOOGLE_CONNECTION as string | undefined)?.trim();

type Organization = { id: string; slug: string; name: string; role: "owner" | "admin" | "member"; membership_id: string };
const RoleContext = createContext<"owner" | "admin" | "member">("member");
export const useOrganizationRole = () => useContext(RoleContext);

function SetupRequired() {
  return <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6"><section className="max-w-xl rounded-2xl border border-white/10 bg-[#0B0E0D] p-8"><h1 className="text-2xl font-semibold">Auth0 setup required</h1><p className="mt-3 text-sm text-[#A6AEA9]">Set VITE_AUTH0_DOMAIN, VITE_AUTH0_CLIENT_ID, and VITE_AUTH0_AUDIENCE in your frontend runtime configuration, then configure the matching API audience and callback URLs in Auth0. Protected application data is unavailable until then.</p></section></div>;
}

function Login() {
  const { loginWithRedirect } = useAuth0();
  const login = (connection?: string) => loginWithRedirect({ authorizationParams: connection ? { connection } : {} });
  return <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6"><section className="w-full max-w-md rounded-2xl border border-white/10 bg-[#0B0E0D] p-8"><p className="text-xs uppercase tracking-widest text-[#B7FF3C]">FlagPilot AI</p><h1 className="mt-2 text-2xl font-semibold">Sign in to continue</h1><p className="mt-2 text-sm text-[#A6AEA9]">Sign-in is handled by Auth0. FlagPilot never receives or stores your password.</p><button className="mt-6 w-full rounded-lg bg-[#B7FF3C] px-4 py-3 font-semibold text-[#050606]" onClick={() => login(databaseConnection)}>Continue with email</button><button className="mt-3 w-full rounded-lg border border-white/15 px-4 py-3 font-semibold" onClick={() => login(googleConnection)}>Continue with Google</button><p className="mt-4 text-xs text-[#A6AEA9]">Email/password and Google options must be enabled for this application in the Auth0 dashboard.</p></section></div>;
}

function OrganizationRequired({ sub, onLogout }: { sub: string; onLogout: () => void }) {
  return <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6"><section className="max-w-xl rounded-2xl border border-white/10 bg-[#0B0E0D] p-8"><h1 className="text-2xl font-semibold">Organization access required</h1><p className="mt-3 text-sm text-[#A6AEA9]">Your account is authenticated but has no active FlagPilot organization membership. Ask an organization Owner to add your existing Auth0 account, or provide this subject to the local administrator for the documented Owner bootstrap procedure.</p><code className="mt-4 block break-all rounded bg-black/40 p-3 text-xs">{sub}</code><button onClick={onLogout} className="mt-5 rounded-lg border border-white/15 px-4 py-2">Sign out</button></section></div>;
}

function Authenticated({ children }: { children: ReactNode }) {
  const auth = useAuth0();
  const [organizations, setOrganizations] = useState<Organization[] | null>(null);
  const [selected, setSelected] = useState("");
  const [failure, setFailure] = useState("");
  const [sessionExpired, setSessionExpired] = useState(false);
  const getToken = auth.getAccessTokenSilently;
  const tokenProvider = useMemo(() => async () => {
    const token = await getToken({ authorizationParams: { audience } });
    if (!token) throw new Error("Auth0 did not return an API access token.");
    return token;
  }, [getToken]);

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
    return () => { configureApiAuth(async () => "", null); selectApiOrganization(null); };
  }, [auth.isAuthenticated, tokenProvider]);

  useEffect(() => {
    const expire = () => setSessionExpired(true);
    window.addEventListener("flagpilot-session-expired", expire);
    return () => window.removeEventListener("flagpilot-session-expired", expire);
  }, []);

  if (auth.isLoading || (auth.isAuthenticated && organizations === null && !failure)) return <div className="min-h-screen bg-[#050606] text-white grid place-items-center">Loading secure session…</div>;
  if (auth.error && !auth.isAuthenticated) return <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6"><section className="max-w-lg rounded-2xl border border-white/10 bg-[#0B0E0D] p-8"><h1 className="text-xl font-semibold">Sign-in could not complete</h1><p className="mt-3 text-sm text-[#A6AEA9]">Check that the selected email/password or Google connection is enabled for this Auth0 application, then try again.</p><button className="mt-5 rounded-lg bg-[#B7FF3C] px-4 py-2 font-semibold text-[#050606]" onClick={() => auth.loginWithRedirect()}>Try again</button></section></div>;
  if (!auth.isAuthenticated) return <Login />;
  if (sessionExpired) return <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6"><div><h1 className="text-xl font-semibold">Session expired</h1><p className="mt-2 text-sm text-[#A6AEA9]">Sign in again to refresh your secure API session.</p><button className="mt-4 rounded-lg bg-[#B7FF3C] px-4 py-2 font-semibold text-[#050606]" onClick={() => auth.loginWithRedirect()}>Sign in again</button></div></div>;
  if (failure) return <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6"><div><p>{failure}</p><button className="mt-4 rounded border border-white/20 px-4 py-2" onClick={() => auth.loginWithRedirect()}>Sign in again</button></div></div>;
  if (!organizations?.length) return <OrganizationRequired sub={auth.user?.sub || ""} onLogout={() => auth.logout({ logoutParams: { returnTo: window.location.origin } })} />;

  if (organizations.length > 1 && !selected) return <div className="min-h-screen bg-[#050606] text-white grid place-items-center p-6"><section className="rounded-2xl border border-white/10 bg-[#0B0E0D] p-8"><h1 className="text-xl font-semibold">Choose an organization</h1><div className="mt-4 grid gap-2">{organizations.map((org) => <button key={org.id} className="rounded-lg border border-white/15 px-4 py-3 text-left" onClick={() => { setSelected(org.id); selectApiOrganization(org.id); }}>{org.name} <span className="text-[#A6AEA9]">· {org.role}</span></button>)}</div></section></div>;
  return <>
    <div className="fixed right-4 top-4 z-[60] flex items-center gap-2 rounded-xl border border-white/10 bg-[#0B0E0D] p-2 text-xs text-white shadow-lg">
      {organizations.length > 1 && <select aria-label="Organization" className="max-w-48 bg-transparent" value={selected} onChange={(e) => { setSelected(e.target.value); selectApiOrganization(e.target.value); window.dispatchEvent(new Event("flagpilot-organization-change")); }}>{organizations.map((org) => <option key={org.id} value={org.id}>{org.name} · {org.role}</option>)}</select>}
      <span>{organizations.find((org) => org.id === selected)?.name} · {auth.user?.name || auth.user?.email || "Signed in"}</span>
      <button className="rounded border border-white/15 px-2 py-1" onClick={() => auth.logout({ logoutParams: { returnTo: window.location.origin } })}>Logout</button>
    </div>
    <RoleContext.Provider value={organizations.find((org) => org.id === selected)?.role || "member"}>{children}</RoleContext.Provider>
  </>;
}

export function AuthGate({ children }: { children: ReactNode }) {
  if (!domain || !clientId || !audience) return <SetupRequired />;
  return <Auth0Provider domain={domain} clientId={clientId} authorizationParams={{ redirect_uri: window.location.origin, audience }} cacheLocation="memory" useRefreshTokens>
    <Authenticated>{children}</Authenticated>
  </Auth0Provider>;
}
