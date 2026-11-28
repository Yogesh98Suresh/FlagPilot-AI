import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiClient } from "../api/client";
import { FeatureProposalModal } from "../components/FeatureProposalModal";
import { FeaturesPage } from "../pages/FeaturesPage";
import type { FeatureProposalResponse, FeatureSummary } from "../types";
import { MAX_PROPOSED_VALUE_BYTES } from "../utils/featureValues";

const SAMPLE_FEATURE: FeatureSummary = {
  id: "306150",
  name: "checkout_one_click",
  description: "One-click checkout flow",
  type: "STANDARD",
  project_id: "56658",
  environment_key: "env_dev",
  environment_name: "Development",
  enabled: false,
  value: false,
  feature_state_id: "1882236",
  source_mode: "live",
};

function makeProposal(overrides?: Partial<FeatureProposalResponse>): FeatureProposalResponse {
  return {
    id: "fprop-001",
    project_id: "56658",
    feature_id: "306150",
    feature_name: "checkout_one_click",
    feature_type: "STANDARD",
    environment_key: "env_dev",
    environment_name: "Development",
    feature_state_id: "1882236",
    source_mode: "live",
    change_enabled: true,
    current_enabled: false,
    proposed_enabled: true,
    change_value: true,
    current_value: false,
    proposed_value: 0,
    validation_status: "warning",
    validation_messages: ["Proposed value type (int) differs from current baseline type (bool)."],
    risk_level: "LOW",
    risk_factors: ["Target environment 'Development' is classified as non-production (development)."],
    ai_assessment: {
      provider: "gemini",
      model: "gemini-2.5-flash",
      requested_model: "gemini-2.5-flash",
      actual_model: "gemini-2.5-flash-lite",
      status: "generated",
      fallback_used: true,
      attempts_count: 2,
      error_category: null,
      generated_at: "2026-11-27T12:00:00Z",
      executive_summary: "Enabling checkout_one_click in Development carries LOW deterministic risk.",
      what_happened: "Flips enabled from false to true and sets numeric value 0.",
      uncertainty_notes: ["SDK cache TTL may delay propagation."],
      implications: ["Blast radius is isolated to Development."],
      recommended_next_steps: ["Rollback by restoring enabled=false, value=false."],
      error_detail: null,
    },
    reason: "Enable QA checkout verification",
    requested_by: "qa-lead",
    status: "pending",
    decided_by: null,
    decision_note: null,
    decided_at: null,
    execution_blocked_reason: null,
    created_at: "2026-11-27T12:00:00Z",
    ...overrides,
  };
}

describe("FeatureProposalModal & Feature Change Proposals Workflow", () => {
  beforeEach(() => {
    if (!window.matchMedia) {
      Object.defineProperty(window, "matchMedia", {
        writable: true,
        value: vi.fn().mockImplementation((query: string) => ({
          matches: false,
          media: query,
          onchange: null,
          addListener: vi.fn(),
          removeListener: vi.fn(),
          addEventListener: vi.fn(),
          removeEventListener: vi.fn(),
          dispatchEvent: vi.fn(),
        })),
      });
    }
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("preserves false, 0, empty string, null, arrays, and objects without sending server-owned metadata", async () => {
    const createSpy = vi
      .spyOn(apiClient, "createFeatureProposal")
      .mockResolvedValue(makeProposal());

    const baseStringFeature: FeatureSummary = {
      ...SAMPLE_FEATURE,
      value: "initial-text",
    };

    const onCreated = vi.fn();
    const { rerender } = render(
      <FeatureProposalModal
        isOpen={true}
        feature={baseStringFeature}
        modePreference="live"
        effectiveMode="live"
        onClose={vi.fn()}
        onCreated={onCreated}
      />
    );

    const changeValCheckbox = screen.getByLabelText("Modify feature value");
    fireEvent.click(changeValCheckbox);
    fireEvent.change(screen.getByLabelText("Change Reason *"), {
      target: { value: "Test typed values" },
    });

    // 1. Boolean false
    fireEvent.change(screen.getByLabelText("Value Type"), { target: { value: "boolean" } });
    fireEvent.click(screen.getByRole("radio", { name: "false" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(1));
    expect(createSpy.mock.calls[0][0]).toEqual({
      feature_id: "306150",
      environment_key: "env_dev",
      change_enabled: false,
      proposed_enabled: null,
      change_value: true,
      proposed_value: false,
      reason: "Test typed values",
      requested_by: "operator",
      mode: "live",
      include_ai_explanation: true,
    });
    expect("project_id" in createSpy.mock.calls[0][0]).toBe(false);

    // 2. Number 0
    fireEvent.change(screen.getByLabelText("Value Type"), { target: { value: "number" } });
    fireEvent.change(screen.getByLabelText("Proposed Number Value"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(2));
    expect(createSpy.mock.calls[1][0].proposed_value).toBe(0);

    // 3. Empty string ""
    fireEvent.change(screen.getByLabelText("Value Type"), { target: { value: "string" } });
    fireEvent.change(screen.getByLabelText(/Proposed String Value/), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(3));
    expect(createSpy.mock.calls[2][0].proposed_value).toBe("");

    // 4. Null
    fireEvent.change(screen.getByLabelText("Value Type"), { target: { value: "null" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(4));
    expect(createSpy.mock.calls[3][0].proposed_value).toBeNull();

    // 5. Array & Object
    fireEvent.change(screen.getByLabelText("Value Type"), { target: { value: "json" } });
    fireEvent.change(screen.getByLabelText("Proposed JSON Payload"), {
      target: { value: '[1, "us-east", false]' },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(5));
    expect(createSpy.mock.calls[4][0].proposed_value).toEqual([1, "us-east", false]);

    fireEvent.change(screen.getByLabelText("Proposed JSON Payload"), {
      target: { value: '{"tier": "pro", "limit": 0}' },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));
    await waitFor(() => expect(createSpy).toHaveBeenCalledTimes(6));
    expect(createSpy.mock.calls[5][0].proposed_value).toEqual({ tier: "pro", limit: 0 });

    // Demo restriction: submit disabled when mode is demo
    rerender(
      <FeatureProposalModal
        isOpen={true}
        feature={baseStringFeature}
        modePreference="demo"
        effectiveMode="demo"
        onClose={vi.fn()}
        onCreated={onCreated}
      />
    );
    expect((screen.getByRole("button", { name: "Submit Change Proposal" }) as HTMLButtonElement).disabled).toBe(
      true
    );
  });

  it("enforces 16 KB boundary, rejects no-op/missing changes, retains form inputs on API error, and supports Escape", async () => {
    const createSpy = vi
      .spyOn(apiClient, "createFeatureProposal")
      .mockRejectedValueOnce(new ApiError("Server validation rejected proposal.", 422, "validation_error"))
      .mockResolvedValueOnce(makeProposal());

    const onClose = vi.fn();
    render(
      <FeatureProposalModal
        isOpen={true}
        feature={SAMPLE_FEATURE}
        modePreference="auto"
        effectiveMode="live"
        onClose={onClose}
        onCreated={vi.fn()}
      />
    );

    const dialog = screen.getByRole("dialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");

    // 1. Neither checkbox selected -> blocked client-side
    fireEvent.change(screen.getByLabelText("Change Reason *"), { target: { value: "My reason" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));
    expect(screen.getByRole("alert").textContent).toContain("Select at least one change");
    expect(createSpy).not.toHaveBeenCalled();

    // 2. Same value as baseline (false === false) -> blocked
    fireEvent.click(screen.getByLabelText("Modify feature value"));
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));
    expect(screen.getByRole("alert").textContent).toContain("matches the current baseline");
    expect(createSpy).not.toHaveBeenCalled();

    // 3. > 16 KB boundary -> blocked
    fireEvent.change(screen.getByLabelText("Value Type"), { target: { value: "string" } });
    fireEvent.change(screen.getByLabelText(/Proposed String Value/), {
      target: { value: "a".repeat(MAX_PROPOSED_VALUE_BYTES - 1) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));
    expect(screen.getByRole("alert").textContent).toContain("16 KB");
    expect(createSpy).not.toHaveBeenCalled();

    // 4. Exact 16 KB boundary passes client check, API 422 error keeps form inputs intact
    const exact16kb = "a".repeat(MAX_PROPOSED_VALUE_BYTES - 2);
    fireEvent.change(screen.getByLabelText(/Proposed String Value/), { target: { value: exact16kb } });
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));

    const errAlert = await screen.findByRole("alert");
    expect(errAlert.textContent).toContain("Server validation rejected proposal.");
    expect((screen.getByLabelText("Change Reason *") as HTMLTextAreaElement).value).toBe("My reason");
    expect((screen.getByLabelText(/Proposed String Value/) as HTMLTextAreaElement).value).toBe(exact16kb);

    // 5. Escape closes modal cleanly
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("integrates creation -> Change Proposals review, filtering, pending count, approval, rejection, and drift/conflict", async () => {
    const pendingProposal = makeProposal();
    const approvedProposal = makeProposal({
      status: "approved",
      decided_by: "reviewer1",
      decision_note: "Verified in Development",
      decided_at: "2026-11-27T12:10:00Z",
      execution_blocked_reason:
        "Proposal approved for audit record only; live Flagsmith execution is disabled (ALLOW_FLAGSMITH_WRITES=false).",
    });

    vi.spyOn(apiClient, "listFeatures").mockResolvedValue({
      mode: "live",
      features: [SAMPLE_FEATURE],
      warnings: [],
    });

    let currentPendingTotal = 0;
    let activeProposal = pendingProposal;

    const listProposalsSpy = vi.spyOn(apiClient, "listFeatureProposals").mockImplementation(async (opts) => {
      if (opts?.status === "pending") {
        return {
          proposals: currentPendingTotal > 0 ? [pendingProposal] : [],
          total: currentPendingTotal,
        };
      }
      if (opts?.status === "approved") {
        return { proposals: [approvedProposal], total: 1 };
      }
      if (opts?.status === "rejected") {
        return { proposals: [], total: 0 };
      }
      return { proposals: [activeProposal], total: 1 };
    });

    vi.spyOn(apiClient, "createFeatureProposal").mockImplementation(async () => {
      currentPendingTotal = 2; // Proves pending badge reads API total even when limit=1!
      activeProposal = pendingProposal;
      return pendingProposal;
    });

    const decideSpy = vi
      .spyOn(apiClient, "decideFeatureProposal")
      .mockRejectedValueOnce(
        new ApiError(
          "Live Flagsmith feature state drifted since proposal creation.",
          409,
          "baseline_drift"
        )
      )
      .mockImplementationOnce(async () => {
        currentPendingTotal = 1;
        activeProposal = approvedProposal;
        return approvedProposal;
      });

    render(<FeaturesPage modePreference="live" onOpenSettings={vi.fn()} />);

    // Wait for catalogue and click Propose Change
    await screen.findByRole("table");
    const proposeBtn = screen.getByRole("button", { name: "Propose Change" });
    fireEvent.click(proposeBtn);

    fireEvent.click(screen.getByLabelText("Modify enabled state"));
    fireEvent.change(screen.getByLabelText("Change Reason *"), {
      target: { value: "Enable QA checkout verification" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit Change Proposal" }));

    // Switches to Change Proposals sub-view with confirmation and Pending count from API total
    const statusBanner = await screen.findByRole("status");
    expect(statusBanner.textContent).toContain("fprop-001");
    expect(screen.getByRole("tab", { name: /Change Proposals/i }).textContent).toContain("2");
    expect(screen.getByRole("button", { name: "Pending (2)" })).toBeTruthy();

    // Proposal details show advisory AI badge, fallback badge, and diff
    const details = screen.getByRole("complementary", { name: "Proposal details" });
    expect(within(details).getByText(/Advisory Only/)).toBeTruthy();
    expect(within(details).getByText("Fallback (2 tries)")).toBeTruthy();
    expect(within(details).getByText("false (Disabled)")).toBeTruthy();
    expect(within(details).getByText(/Proposed:\s*true \(Enabled\)/)).toBeTruthy();

    // Attempt approval -> hits 409 baseline drift error first
    fireEvent.click(screen.getByRole("button", { name: "Approve Proposal" }));
    expect(screen.getByText(/Confirm Approval:/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Confirm Approval" }));

    const driftAlert = await screen.findByRole("alert");
    expect(driftAlert.textContent).toContain("drifted");
    expect(screen.getByRole("button", { name: "Reject Stale Proposal" })).toBeTruthy();

    // Retry approval -> succeeds cleanly (status approved, execution blocked reason shown)
    fireEvent.click(screen.getByRole("button", { name: "Confirm Approval" }));
    await waitFor(() => {
      expect(within(details).getByText(/ALLOW_FLAGSMITH_WRITES=false/)).toBeTruthy();
    });
    expect(decideSpy).toHaveBeenCalledTimes(2);

    // Filter by Approved calls API with status=approved
    fireEvent.click(screen.getByRole("button", { name: "Approved" }));
    await waitFor(() => {
      expect(listProposalsSpy).toHaveBeenCalledWith(
        expect.objectContaining({ status: "approved" })
      );
    });
  });

  it("handles 409 double-decision conflicts and Reject Proposal confirmation cleanly", async () => {
    const pendingProposal = makeProposal({ id: "fprop-rej-1" });
    const rejectedProposal = makeProposal({
      id: "fprop-rej-1",
      status: "rejected",
      decided_by: "lead",
      decision_note: "Not needed",
      decided_at: "2026-11-27T12:15:00Z",
    });

    vi.spyOn(apiClient, "listFeatures").mockResolvedValue({
      mode: "live",
      features: [SAMPLE_FEATURE],
      warnings: [],
    });

    let current = pendingProposal;
    vi.spyOn(apiClient, "listFeatureProposals").mockImplementation(async () => ({
      proposals: [current],
      total: current.status === "pending" ? 1 : 0,
    }));

    vi.spyOn(apiClient, "decideFeatureProposal")
      .mockRejectedValueOnce(new ApiError("Proposal already finalized.", 409, "conflict"))
      .mockImplementationOnce(async () => {
        current = rejectedProposal;
        return rejectedProposal;
      });

    render(<FeaturesPage modePreference="live" onOpenSettings={vi.fn()} />);
    await screen.findByRole("table");

    fireEvent.click(screen.getByRole("tab", { name: /Change Proposals/i }));
    await screen.findByRole("complementary", { name: "Proposal details" });

    fireEvent.click(screen.getByRole("button", { name: "Reject Proposal" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm Rejection" }));

    const conflictAlert = await screen.findByRole("alert");
    expect(conflictAlert.textContent).toContain("already finalized");
    expect(screen.getByRole("button", { name: "Refresh Proposal List" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Confirm Rejection" }));
    await waitFor(() => {
      expect(screen.getByText("Decision Recorded")).toBeTruthy();
    });
  });

  it("blocks proposal creation in Demo mode", async () => {
    vi.spyOn(apiClient, "listFeatures").mockResolvedValue({
      mode: "demo",
      features: [],
      warnings: ["The feature catalogue is live-only; demo mode does not simulate project feature flags."],
    });
    vi.spyOn(apiClient, "listFeatureProposals").mockResolvedValue({ proposals: [], total: 0 });

    render(<FeaturesPage modePreference="demo" onOpenSettings={vi.fn()} />);
    expect(await screen.findByText("Feature Catalogue is Live-Only")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Propose Change" })).toBeNull();
  });
});
