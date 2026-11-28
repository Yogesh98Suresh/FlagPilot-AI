import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiClient } from "../api/client";

describe("apiClient feature catalogue and proposals", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("requests /api/features with mode query parameter only when environmentKey is omitted", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          mode: "live",
          features: [],
          warnings: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    const res = await apiClient.listFeatures("live");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/features?mode=live");
    expect(res).toEqual({ mode: "live", features: [], warnings: [] });
  });

  it("includes environment_key query parameter when provided", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          mode: "auto",
          features: [],
          warnings: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    await apiClient.listFeatures("auto", "env_prod_123");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/features?mode=auto&environment_key=env_prod_123");
  });

  it("throws ApiError with structured code and status on object-shaped FastAPI errors", async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            detail: {
              code: "unconfigured",
              message: "FLAGSMITH_API_TOKEN is missing.",
            },
          }),
          { status: 503, headers: { "Content-Type": "application/json" } }
        )
    );
    vi.stubGlobal("fetch", fetchMock);

    let caught: unknown;
    try {
      await apiClient.listFeatures("live");
    } catch (err) {
      caught = err;
    }

    expect(caught).toBeInstanceOf(ApiError);
    expect(caught).toMatchObject({
      status: 503,
      code: "unconfigured",
      message: "FLAGSMITH_API_TOKEN is missing.",
    });
  });

  it("formats array-shaped FastAPI 422 validation errors into ApiError", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: [
            {
              type: "string_too_short",
              loc: ["body", "reason"],
              msg: "String should have at least 1 character",
            },
            {
              type: "literal_error",
              loc: ["body", "mode"],
              msg: "Input should be 'auto' or 'live'",
            },
          ],
        }),
        { status: 422, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    let caught: unknown;
    try {
      await apiClient.createFeatureProposal({
        feature_id: "306150",
        environment_key: "env_dev",
        change_enabled: true,
        proposed_enabled: true,
        change_value: false,
        proposed_value: null,
        reason: "",
      });
    } catch (err) {
      caught = err;
    }

    expect(caught).toBeInstanceOf(ApiError);
    expect(caught).toMatchObject({
      status: 422,
      code: "validation_error",
      message:
        "reason: String should have at least 1 character; mode: Input should be 'auto' or 'live'",
    });
  });

  it("serializes listFeatureProposals, getFeatureProposal, createFeatureProposal, and decideFeatureProposal", async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(JSON.stringify({ proposals: [], total: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
    );
    vi.stubGlobal("fetch", fetchMock);

    await apiClient.listFeatureProposals();
    expect(fetchMock.mock.calls[0][0]).toBe("/api/feature-proposals");

    await apiClient.listFeatureProposals({
      status: "pending",
      featureId: "306150",
      environmentKey: "env-dev",
      limit: 20,
      offset: 5,
    });
    expect(fetchMock.mock.calls[1][0]).toBe(
      "/api/feature-proposals?status=pending&feature_id=306150&environment_key=env-dev&limit=20&offset=5"
    );

    await apiClient.getFeatureProposal("fprop-abc/1");
    expect(fetchMock.mock.calls[2][0]).toBe("/api/feature-proposals/fprop-abc%2F1");

    await apiClient.createFeatureProposal({
      feature_id: "306150",
      environment_key: "env-dev",
      change_enabled: true,
      proposed_enabled: true,
      change_value: true,
      proposed_value: false,
      reason: "Enable",
    });
    expect(fetchMock.mock.calls[3][0]).toBe("/api/feature-proposals");
    expect(fetchMock.mock.calls[3][1]?.method).toBe("POST");

    await apiClient.decideFeatureProposal("fprop-1", {
      decision: "approve",
      decision_note: "LGTM",
      decided_by: "alice",
    });
    expect(fetchMock.mock.calls[4][0]).toBe("/api/feature-proposals/fprop-1/decide");
    expect(fetchMock.mock.calls[4][1]?.method).toBe("POST");
  });
});
