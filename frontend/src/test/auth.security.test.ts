import { afterEach, describe, expect, it, vi } from "vitest";
import { apiClient, configureApiAuth, selectApiOrganization } from "../api/client";

describe("Frontend Auth, Session Invalidation, and Logout", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    configureApiAuth(async () => "", null);
    selectApiOrganization(null);
  });

  it("attaches Bearer token and X-Organization-Id headers when configured", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "usr-1", sub: "auth0|test" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    configureApiAuth(async () => "mock-jwt-token-123", "org_local_dev");
    await apiClient.getCurrentUser();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const headers = fetchMock.mock.calls[0][1]?.headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer mock-jwt-token-123");
    expect(headers.get("X-Organization-Id")).toBe("org_local_dev");
  });

  it("apiClient.logout calls POST /api/auth/logout and clears auth state", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string) => {
      if (url === "/api/auth/logout") {
        return new Response(JSON.stringify({ status: "logged_out", sub: "auth0|test" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ status: "ok" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    configureApiAuth(async () => "mock-jwt-token-123", "org_local_dev");
    await apiClient.logout();

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/auth/logout",
      expect.objectContaining({ method: "POST" })
    );

    // After logout, subsequent call should have no bearer and no org header
    await apiClient.getHealth();
    const lastCallHeaders = fetchMock.mock.calls[1][1]?.headers as Headers;
    expect(lastCallHeaders.get("Authorization")).toBeNull();
    expect(lastCallHeaders.get("X-Organization-Id")).toBeNull();
  });

  it("dispatches flagpilot-session-expired on 401 unauthorized responses", async () => {
    const dispatchSpy = vi.spyOn(window, "dispatchEvent");
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: { code: "invalid_access_token", message: "Token expired or revoked." },
        }),
        { status: 401, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    configureApiAuth(async () => "expired-token", null);

    await expect(apiClient.getCurrentUser()).rejects.toThrow();

    expect(dispatchSpy).toHaveBeenCalled();
    const event = dispatchSpy.mock.calls.find(
      (c) => c[0] instanceof Event && c[0].type === "flagpilot-session-expired"
    );
    expect(event).toBeDefined();
  });

  it("dispatches flagpilot-session-expired when response detail has session_revoked or invalid_access_token code", async () => {
    const dispatchSpy = vi.spyOn(window, "dispatchEvent");
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: { code: "session_revoked", message: "This session has been logged out and invalidated." },
        }),
        { status: 401, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiClient.listFeatures("demo")).rejects.toThrow();

    expect(dispatchSpy).toHaveBeenCalled();
    const event = dispatchSpy.mock.calls.find(
      (c) => c[0] instanceof Event && c[0].type === "flagpilot-session-expired"
    );
    expect(event).toBeDefined();
  });
});
