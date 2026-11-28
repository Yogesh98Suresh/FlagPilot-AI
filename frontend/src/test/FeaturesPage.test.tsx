import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiClient } from "../api/client";
import { TopNav } from "../components/TopNav";
import { FeaturesPage } from "../pages/FeaturesPage";
import type { FeatureSummary, FeaturesListResponse } from "../types";

const MULTI_ENV_FEATURES: FeatureSummary[] = [
  {
    id: "306150",
    name: "checkout_one_click",
    description: "One-click checkout flow",
    type: "STANDARD",
    project_id: "56658",
    environment_key: "env_dev",
    environment_name: "Development",
    enabled: false,
    value: false,
    feature_state_id: "fs_dev_1",
    source_mode: "live",
  },
  {
    id: "306150",
    name: "checkout_one_click",
    description: "One-click checkout flow",
    type: "STANDARD",
    project_id: "56658",
    environment_key: "env_prod",
    environment_name: "Production",
    enabled: true,
    value: true,
    feature_state_id: "fs_prod_1",
    source_mode: "live",
  },
  {
    id: "400001",
    name: "retry_backoff_seconds",
    description: "Zero retry delay test",
    type: "STANDARD",
    project_id: "56658",
    environment_key: "env_staging",
    environment_name: "Staging",
    enabled: true,
    value: 0,
    feature_state_id: "fs_stg_2",
    source_mode: "live",
  },
  {
    id: "400002",
    name: "empty_banner_copy",
    description: "Blank override string",
    type: "STANDARD",
    project_id: "56658",
    environment_key: "env_dev",
    environment_name: "Development",
    enabled: false,
    value: "",
    feature_state_id: "fs_dev_3",
    source_mode: "live",
  },
  {
    id: "400003",
    name: "nullable_experiment_flag",
    description: "No value configured",
    type: "STANDARD",
    project_id: "56658",
    environment_key: "env_prod",
    environment_name: "Production",
    enabled: null,
    value: null,
    feature_state_id: null,
    source_mode: "live",
  },
  {
    id: "400004",
    name: "allowed_regions",
    description: "Array configuration list",
    type: "MULTIVARIATE",
    project_id: "56658",
    environment_key: "env_staging",
    environment_name: "Staging",
    enabled: true,
    value: [1, "us-east", false],
    feature_state_id: "fs_stg_5",
    source_mode: "live",
  },
  {
    id: "400005",
    name: "pricing_matrix",
    description: "Structured object payload",
    type: "MULTIVARIATE",
    project_id: "56658",
    environment_key: "env_prod",
    environment_name: "Production",
    enabled: null,
    value: { tier: "pro", limit: 0 },
    feature_state_id: null,
    source_mode: "live",
  },
];

function createDeferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("FeaturesPage", () => {
  beforeEach(() => {
    vi.spyOn(apiClient, "listFeatureProposals").mockResolvedValue({
      proposals: [],
      total: 0,
    });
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

  it("renders multi-environment features, duplicate IDs, enabled/disabled/unavailable states, and falsy/complex values", async () => {
    vi.spyOn(apiClient, "listFeatures").mockResolvedValue({
      mode: "live",
      features: MULTI_ENV_FEATURES,
      warnings: [],
    });

    render(<FeaturesPage modePreference="live" onOpenSettings={vi.fn()} />);

    const table = await screen.findByRole("table");
    const rows = within(table).getAllByRole("row");
    // 1 header row + 7 data rows (duplicate id "306150" rendered twice across Development & Production)
    expect(rows).toHaveLength(8);
    expect(screen.getAllByText("ID: 306150")).toHaveLength(2);

    // Summary counts: 7 total, 3 enabled, 2 disabled, 2 unavailable
    expect(screen.getByText("7 features")).toBeTruthy();
    const totalCard = screen.getByText("Flag entries in current response").parentElement!;
    const enabledCard = screen.getByText("enabled: true").closest("p")!.parentElement!;
    const disabledCard = screen.getByText("enabled: false").closest("p")!.parentElement!;
    const unavailableCard = screen.getByText(/Environment state unknown/).parentElement!;
    expect(within(totalCard).getByText("7")).toBeTruthy();
    expect(within(enabledCard).getByText("3")).toBeTruthy();
    expect(within(disabledCard).getByText("2")).toBeTruthy();
    expect(within(unavailableCard).getByText("2")).toBeTruthy();

    // First duplicate row (Development, enabled: false, value: false) is initially selected
    const inspector = screen.getByRole("complementary", { name: "Feature details" });
    expect(within(inspector).getByText("false (Disabled)")).toBeTruthy();
    expect(within(inspector).getByText("Development")).toBeTruthy();
    expect(within(inspector).getByText("type: boolean")).toBeTruthy();
    expect(within(inspector).getByText("false")).toBeTruthy();

    // Click second duplicate row (Production, enabled: true, value: true)
    const prodRow = screen.getByRole("row", {
      name: "Inspect feature checkout_one_click in Production",
    });
    fireEvent.click(prodRow);
    expect(within(inspector).getByText("true (Enabled)")).toBeTruthy();
    expect(within(inspector).getByText("Production")).toBeTruthy();
    expect(within(inspector).getByText("true")).toBeTruthy();

    // Verify 0 (number)
    fireEvent.click(screen.getByRole("row", { name: "Inspect feature retry_backoff_seconds in Staging" }));
    expect(within(inspector).getByText("type: number")).toBeTruthy();
    expect(within(inspector).getByText("0")).toBeTruthy();

    // Verify "" (empty string)
    fireEvent.click(screen.getByRole("row", { name: "Inspect feature empty_banner_copy in Development" }));
    expect(within(table).getByText('"" (empty)')).toBeTruthy();
    expect(within(inspector).getByText("type: string (empty)")).toBeTruthy();
    expect(within(inspector).getByText('""')).toBeTruthy();

    // Verify null
    fireEvent.click(
      screen.getByRole("row", { name: "Inspect feature nullable_experiment_flag in Production" })
    );
    expect(within(inspector).getByText("null (Unavailable)")).toBeTruthy();
    expect(within(inspector).getByText("type: null")).toBeTruthy();
    expect(within(inspector).getByText("null")).toBeTruthy();

    // Verify array
    fireEvent.click(screen.getByRole("row", { name: "Inspect feature allowed_regions in Staging" }));
    expect(within(inspector).getByText("type: array (3)")).toBeTruthy();
    expect(within(table).getByText('[1,"us-east",false]')).toBeTruthy();

    // Verify object
    fireEvent.click(screen.getByRole("row", { name: "Inspect feature pricing_matrix in Production" }));
    expect(within(inspector).getByText("type: object (2 keys)")).toBeTruthy();
    expect(within(table).getByText('{"tier":"pro","limit":0}')).toBeTruthy();
  });

  it("supports combined search, environment, and status filters plus Clear filters and keyboard row selection", async () => {
    vi.spyOn(apiClient, "listFeatures").mockResolvedValue({
      mode: "live",
      features: MULTI_ENV_FEATURES,
      warnings: [],
    });

    render(<FeaturesPage modePreference="live" onOpenSettings={vi.fn()} />);
    await screen.findByRole("table");

    const searchInput = screen.getByLabelText("Search features by name or description");
    const envSelect = screen.getByLabelText("Environment") as HTMLSelectElement;

    // Populated environments: All + Development, Production, Staging
    const optionLabels = Array.from(envSelect.options).map((o) => o.text);
    expect(optionLabels).toEqual([
      "All Environments (3)",
      "Development",
      "Production",
      "Staging",
    ]);

    // Combine search ("checkout") + Environment (Production) + Status (Enabled)
    fireEvent.change(searchInput, { target: { value: "checkout" } });
    fireEvent.change(envSelect, { target: { value: "env_prod" } });
    const statusGroup = screen.getByRole("group", { name: "Filter features by status" });
    const enabledBtn = within(statusGroup).getByRole("button", { name: "Enabled" });
    fireEvent.click(enabledBtn);

    expect(enabledBtn.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText("1 / 7 features")).toBeTruthy();

    // Keyboard activation (Enter / Space) on desktop table rows
    const prodRow = screen.getByRole("row", {
      name: "Inspect feature checkout_one_click in Production",
    });
    expect(prodRow.getAttribute("data-selected")).toBe("true");

    // Clear filters resets all controls
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect((searchInput as HTMLInputElement).value).toBe("");
    expect(envSelect.value).toBe("all");
    expect(within(statusGroup).getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText("7 features")).toBeTruthy();

    // Select another row using keyboard Enter and Space
    const stagingRow = screen.getByRole("row", {
      name: "Inspect feature retry_backoff_seconds in Staging",
    });
    fireEvent.keyDown(stagingRow, { key: "Enter" });
    expect(stagingRow.getAttribute("data-selected")).toBe("true");
    const inspector = screen.getByRole("complementary", { name: "Feature details" });
    expect(within(inspector).getByRole("heading", { name: "retry_backoff_seconds" })).toBeTruthy();

    const devEmptyRow = screen.getByRole("row", {
      name: "Inspect feature empty_banner_copy in Development",
    });
    fireEvent.keyDown(devEmptyRow, { key: " " });
    expect(devEmptyRow.getAttribute("data-selected")).toBe("true");
    expect(within(inspector).getByRole("heading", { name: "empty_banner_copy" })).toBeTruthy();
  });

  it("handles loading, API error categories, Open Settings, and Retry recovery", async () => {
    const onOpenSettings = vi.fn();
    const listSpy = vi
      .spyOn(apiClient, "listFeatures")
      .mockRejectedValueOnce(new ApiError("Missing token", 503, "unconfigured"))
      .mockResolvedValueOnce({
        mode: "live",
        features: [MULTI_ENV_FEATURES[0]],
        warnings: ["Partial state warning"],
      });

    render(<FeaturesPage modePreference="live" onOpenSettings={onOpenSettings} />);

    // Initial loading state
    expect(screen.getByText("Loading...")).toBeTruthy();

    // 503 error state appears
    expect(await screen.findByText("Flagsmith Live Credentials Not Configured")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open Settings" }));
    expect(onOpenSettings).toHaveBeenCalledTimes(1);

    // Retry recovers and renders live feature + warning banner
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    const table = await screen.findByRole("table");
    expect(within(table).getByText("checkout_one_click")).toBeTruthy();
    expect(screen.getByText("Partial state warning")).toBeTruthy();
    expect(listSpy).toHaveBeenCalledTimes(2);
  });

  it("displays specific banners for 401 auth errors, 429 rate limits, and demo mode", async () => {
    const onModeChange = vi.fn();
    const listSpy = vi
      .spyOn(apiClient, "listFeatures")
      .mockRejectedValueOnce(new ApiError("Invalid API key", 401, "auth_failed"))
      .mockRejectedValueOnce(new ApiError("Too many requests", 429, "rate_limited"))
      .mockResolvedValueOnce({
        mode: "demo",
        features: [],
        warnings: ["The feature catalogue is live-only; demo mode does not simulate project feature flags."],
      });

    const { rerender } = render(
      <FeaturesPage modePreference="live" onOpenSettings={vi.fn()} onModeChange={onModeChange} />
    );
    expect(await screen.findByText("Flagsmith Authentication or Permission Error")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Flagsmith Rate Limit Reached")).toBeTruthy();

    rerender(<FeaturesPage modePreference="demo" onOpenSettings={vi.fn()} onModeChange={onModeChange} />);
    expect(await screen.findByText("Feature Catalogue is Live-Only")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Switch to Live Mode" }));
    expect(onModeChange).toHaveBeenCalledWith("live");
    expect(listSpy).toHaveBeenCalledTimes(3);
  });

  it("ignores stale out-of-order responses and clears stale live features on failed mode switch", async () => {
    const req1 = createDeferred<FeaturesListResponse>();
    const req2 = createDeferred<FeaturesListResponse>();
    const req3 = createDeferred<FeaturesListResponse>();

    vi.spyOn(apiClient, "listFeatures")
      .mockReturnValueOnce(req1.promise)
      .mockReturnValueOnce(req2.promise)
      .mockReturnValueOnce(req3.promise);

    const { rerender } = render(<FeaturesPage modePreference="live" onOpenSettings={vi.fn()} />);

    // Rapidly switch mode before req1 settles
    rerender(<FeaturesPage modePreference="auto" onOpenSettings={vi.fn()} />);

    // Newer request (req2) resolves first
    req2.resolve({
      mode: "live",
      features: [MULTI_ENV_FEATURES[1]],
      warnings: [],
    });
    const table = await screen.findByRole("table");
    expect(within(table).getByText("Production")).toBeTruthy();

    // Older request (req1) resolves late with a different feature — must be ignored
    req1.resolve({
      mode: "live",
      features: [
        {
          ...MULTI_ENV_FEATURES[0],
          id: "999999",
          name: "stale_flag_should_not_appear",
        },
      ],
      warnings: [],
    });

    await waitFor(() => {
      expect(screen.queryByText("stale_flag_should_not_appear")).toBeNull();
    });
    expect(within(table).getByText("checkout_one_click")).toBeTruthy();

    // Switch mode and fail -> must clear previously displayed live features
    rerender(<FeaturesPage modePreference="live" onOpenSettings={vi.fn()} />);
    req3.reject(new Error("Network dropped"));
    expect(await screen.findByText("Network or Backend Connection Error")).toBeTruthy();
    expect(screen.queryByText("checkout_one_click")).toBeNull();
  });
});

describe("TopNav accessibility", () => {
  afterEach(() => {
    cleanup();
  });

  it("exposes current page semantics and Escape-dismissible mobile menu", () => {
    const onNavigate = vi.fn();
    render(
      <TopNav
        activeTab="features"
        onNavigate={onNavigate}
        connection={null}
        modePreference="auto"
        onModeChange={vi.fn()}
      />
    );

    const featuresDesktopBtn = screen.getByRole("button", { name: "Features" });
    expect(featuresDesktopBtn.getAttribute("aria-current")).toBe("page");

    const toggle = screen.getByRole("button", { name: "Toggle navigation menu" });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(toggle.getAttribute("aria-controls")).toBe("mobile-nav-menu");

    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    const mobileNav = screen.getByRole("navigation", { name: "Mobile navigation" });
    expect(mobileNav.id).toBe("mobile-nav-menu");

    // Works even when focus remains on the hamburger toggle button
    fireEvent.keyDown(toggle, { key: "Escape" });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("navigation", { name: "Mobile navigation" })).toBeNull();
  });
});
