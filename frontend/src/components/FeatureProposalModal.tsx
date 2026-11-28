import { useEffect, useId, useMemo, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, ShieldAlert, X } from "lucide-react";
import { ApiError, apiClient } from "../api/client";
import type {
  FeatureProposalResponse,
  FeatureSummary,
  ModePreference,
} from "../types";
import {
  MAX_PROPOSED_VALUE_BYTES,
  formatFeatureValue,
  strictValueEqual,
  utf8ByteLength,
} from "../utils/featureValues";

export type ValueEditorKind = "boolean" | "number" | "string" | "json" | "null";

interface FeatureProposalModalProps {
  isOpen: boolean;
  feature: FeatureSummary | null;
  modePreference: ModePreference;
  effectiveMode: "live" | "demo" | "unconfigured" | null;
  initialReason?: string;
  onClose: () => void;
  onCreated: (proposal: FeatureProposalResponse) => void;
}

function inferValueKind(val: unknown): ValueEditorKind {
  if (val === null || val === undefined) return "null";
  if (typeof val === "boolean") return "boolean";
  if (typeof val === "number") return "number";
  if (typeof val === "string") return "string";
  return "json";
}

export function FeatureProposalModal({
  isOpen,
  feature,
  modePreference,
  effectiveMode,
  initialReason = "",
  onClose,
  onCreated,
}: FeatureProposalModalProps) {
  const titleId = useId();
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const initialFocusRef = useRef<HTMLInputElement | null>(null);

  const [changeEnabled, setChangeEnabled] = useState(false);
  const [proposedEnabled, setProposedEnabled] = useState<boolean>(true);
  const [changeValue, setChangeValue] = useState(false);
  const [valueKind, setValueKind] = useState<ValueEditorKind>("boolean");
  const [booleanInput, setBooleanInput] = useState<boolean>(false);
  const [numberInput, setNumberInput] = useState<string>("0");
  const [stringInput, setStringInput] = useState<string>("");
  const [jsonInput, setJsonInput] = useState<string>("{}");
  const [reason, setReason] = useState<string>("");
  const [requestedBy, setRequestedBy] = useState<string>("operator");
  const [includeAiExplanation, setIncludeAiExplanation] = useState<boolean>(true);

  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Reset fields cleanly whenever modal opens for a selected feature
  useEffect(() => {
    if (!isOpen || !feature) return;

    previousFocusRef.current = document.activeElement as HTMLElement | null;

    const inferredKind = inferValueKind(feature.value);
    setChangeEnabled(false);
    setProposedEnabled(feature.enabled === null ? true : !feature.enabled);
    setChangeValue(false);
    setValueKind(inferredKind);
    setBooleanInput(typeof feature.value === "boolean" ? feature.value : false);
    setNumberInput(typeof feature.value === "number" ? String(feature.value) : "0");
    setStringInput(typeof feature.value === "string" ? feature.value : "");
    setJsonInput(
      feature.value !== null && typeof feature.value === "object"
        ? JSON.stringify(feature.value, null, 2)
        : "{}"
    );
    setReason(initialReason);
    setRequestedBy("operator");
    setIncludeAiExplanation(true);
    setFormError(null);
    setSubmitting(false);

    const raf = window.requestAnimationFrame(() => {
      initialFocusRef.current?.focus();
    });
    return () => {
      window.cancelAnimationFrame(raf);
    };
  }, [isOpen, feature, initialReason]);

  // Restore focus to trigger when modal closes
  useEffect(() => {
    if (isOpen) return;
    const prev = previousFocusRef.current;
    if (prev && typeof prev.focus === "function") {
      prev.focus();
      previousFocusRef.current = null;
    }
  }, [isOpen]);

  // Close on Escape unless submission is in flight
  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting) {
        e.preventDefault();
        onClose();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [isOpen, submitting, onClose]);

  const parsedValueState = useMemo((): {
    ok: boolean;
    value: unknown;
    bytes: number;
    error?: string;
  } => {
    if (!changeValue) {
      return { ok: true, value: null, bytes: 0 };
    }

    let parsed: unknown = null;
    if (valueKind === "null") {
      parsed = null;
    } else if (valueKind === "boolean") {
      parsed = booleanInput;
    } else if (valueKind === "number") {
      const trimmed = numberInput.trim();
      if (!trimmed) {
        return { ok: false, value: null, bytes: 0, error: "Enter a valid finite number." };
      }
      const num = Number(trimmed);
      if (!Number.isFinite(num)) {
        return { ok: false, value: null, bytes: 0, error: "Number must be finite (no NaN or Infinity)." };
      }
      parsed = num;
    } else if (valueKind === "string") {
      parsed = stringInput;
    } else {
      const trimmed = jsonInput.trim();
      if (!trimmed) {
        return { ok: false, value: null, bytes: 0, error: "Enter valid JSON (for example {} or [])." };
      }
      try {
        parsed = JSON.parse(trimmed);
      } catch (err) {
        return {
          ok: false,
          value: null,
          bytes: 0,
          error: `Invalid JSON: ${err instanceof Error ? err.message : "parse failed"}`,
        };
      }
    }

    let serialized = "";
    try {
      serialized = JSON.stringify(parsed) ?? "null";
    } catch {
      return { ok: false, value: null, bytes: 0, error: "Proposed value is not JSON serializable." };
    }
    const bytes = utf8ByteLength(serialized);
    if (bytes > MAX_PROPOSED_VALUE_BYTES) {
      return {
        ok: false,
        value: parsed,
        bytes,
        error: `Proposed value exceeds the ${MAX_PROPOSED_VALUE_BYTES.toLocaleString()} byte (16 KB) limit (${bytes.toLocaleString()} bytes).`,
      };
    }

    return { ok: true, value: parsed, bytes };
  }, [changeValue, valueKind, booleanInput, numberInput, stringInput, jsonInput]);

  if (!isOpen || !feature) {
    return null;
  }

  const canProposeInCurrentMode =
    effectiveMode === "live" &&
    modePreference !== "demo" &&
    Boolean(feature.environment_key.trim());

  const currentValFormatted = formatFeatureValue(feature.value);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canProposeInCurrentMode) {
      setFormError(
        "Change proposals require an active Live Flagsmith feature with a valid environment key."
      );
      return;
    }

    if (!changeEnabled && !changeValue) {
      setFormError("Select at least one change: Modify enabled state or Modify feature value.");
      return;
    }

    if (changeEnabled && feature.enabled !== null && proposedEnabled === feature.enabled) {
      setFormError(
        "Proposed enabled state matches the current baseline. Choose the opposite state or uncheck Modify enabled state."
      );
      return;
    }

    if (changeValue) {
      if (!parsedValueState.ok) {
        setFormError(parsedValueState.error || "Invalid proposed feature value.");
        return;
      }
      if (feature.feature_state_id !== null && strictValueEqual(parsedValueState.value, feature.value)) {
        setFormError(
          "Proposed feature value matches the current baseline. Enter a different value or uncheck Modify feature value."
        );
        return;
      }
    }

    const cleanReason = reason.trim();
    if (!cleanReason) {
      setFormError("Provide a clear reason describing why this change is proposed.");
      return;
    }

    const cleanRequester = requestedBy.trim();
    if (!cleanRequester) {
      setFormError("Provide a requester identifier.");
      return;
    }

    setSubmitting(true);
    setFormError(null);
    try {
      const created = await apiClient.createFeatureProposal({
        feature_id: feature.id,
        environment_key: feature.environment_key,
        change_enabled: changeEnabled,
        proposed_enabled: changeEnabled ? proposedEnabled : null,
        change_value: changeValue,
        proposed_value: changeValue ? parsedValueState.value : null,
        reason: cleanReason,
        requested_by: cleanRequester,
        mode: modePreference === "live" ? "live" : "auto",
        include_ai_explanation: includeAiExplanation,
      });
      onCreated(created);
    } catch (err) {
      if (err instanceof ApiError) {
        setFormError(err.message);
      } else {
        setFormError(err instanceof Error ? err.message : "Failed to submit feature change proposal.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-3 sm:p-5 overflow-y-auto"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget && !submitting) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="w-full max-w-2xl rounded-2xl border border-white/15 bg-[#0B0E0D] shadow-2xl overflow-hidden my-auto"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-white/10 px-5 py-4 sm:px-6">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-[#B7FF3C]/30 bg-[#B7FF3C]/10 px-2.5 py-0.5 font-mono text-[11px] text-[#B7FF3C]">
              Human-Gated Proposal • Read-Only Flagsmith
            </div>
            <h2 id={titleId} className="font-display text-xl font-bold text-white mt-2">
              Propose Feature Flag Change
            </h2>
            <p className="text-xs text-[#A6AEA9] mt-0.5">
              Submitting records an audited proposal validated against live Flagsmith. No Flagsmith write is executed.
            </p>
          </div>
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            aria-label="Close proposal dialog"
            className="rounded-lg border border-white/10 bg-[#111613] p-2 text-[#A6AEA9] hover:text-white hover:border-white/25 focus-visible:outline-2 focus-visible:outline-[#B7FF3C] disabled:opacity-50 cursor-pointer"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 sm:p-6 space-y-5 max-h-[82vh] overflow-y-auto">
          {/* Read-only Baseline Context */}
          <div className="rounded-xl border border-white/10 bg-[#050606] p-4 space-y-2 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-sm font-semibold text-white">{feature.name}</span>
              <span className="rounded border border-white/12 bg-[#111613] px-2 py-0.5 font-mono text-[11px] text-[#A6AEA9]">
                {feature.environment_name || feature.environment_key} • {feature.type || "STANDARD"}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1 text-[#A6AEA9]">
              <div>
                Current Enabled:{" "}
                <span className="font-mono text-white">
                  {feature.enabled === true
                    ? "true (Enabled)"
                    : feature.enabled === false
                    ? "false (Disabled)"
                    : "null (Unavailable)"}
                </span>
              </div>
              <div className="truncate">
                Current Value:{" "}
                <code className="font-mono text-white" title={currentValFormatted.full}>
                  {currentValFormatted.preview}
                </code>
              </div>
            </div>
          </div>

          {!canProposeInCurrentMode && (
            <div
              role="alert"
              className="rounded-xl border border-[#FF786E]/40 bg-[#FF786E]/10 px-4 py-3 text-xs text-[#FF786E] flex items-start gap-2.5"
            >
              <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>
                Feature change proposals are disabled in Demo mode or when a live environment key is unavailable. Switch to Live mode first.
              </span>
            </div>
          )}

          {/* Change Enabled State */}
          <div className="rounded-xl border border-white/10 bg-[#050606]/70 p-4 space-y-3">
            <label
              htmlFor="proposal-change-enabled"
              className="flex items-center gap-2.5 text-sm font-medium text-white cursor-pointer"
            >
              <input
                ref={initialFocusRef}
                id="proposal-change-enabled"
                type="checkbox"
                checked={changeEnabled}
                onChange={(e) => {
                  setChangeEnabled(e.target.checked);
                  setFormError(null);
                }}
                className="h-4 w-4 rounded border-white/25 bg-[#050606] accent-[#B7FF3C] focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
              />
              <span>Modify enabled state</span>
            </label>

            {changeEnabled && (
              <div className="pl-6 space-y-2">
                <span className="block text-xs text-[#A6AEA9]">Proposed Enabled State</span>
                <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Proposed enabled state">
                  <button
                    type="button"
                    role="radio"
                    aria-checked={proposedEnabled === true}
                    onClick={() => {
                      setProposedEnabled(true);
                      setFormError(null);
                    }}
                    className={`rounded-lg border px-3.5 py-2 text-xs font-medium cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                      proposedEnabled === true
                        ? "border-[#B7FF3C]/50 bg-[#B7FF3C]/15 text-[#B7FF3C] font-semibold"
                        : "border-white/10 bg-[#0B0E0D] text-[#A6AEA9] hover:text-white"
                    }`}
                  >
                    Enabled (true)
                  </button>
                  <button
                    type="button"
                    role="radio"
                    aria-checked={proposedEnabled === false}
                    onClick={() => {
                      setProposedEnabled(false);
                      setFormError(null);
                    }}
                    className={`rounded-lg border px-3.5 py-2 text-xs font-medium cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                      proposedEnabled === false
                        ? "border-[#FF786E]/50 bg-[#FF786E]/15 text-[#FF786E] font-semibold"
                        : "border-white/10 bg-[#0B0E0D] text-[#A6AEA9] hover:text-white"
                    }`}
                  >
                    Disabled (false)
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Change Feature Value */}
          <div className="rounded-xl border border-white/10 bg-[#050606]/70 p-4 space-y-3">
            <label
              htmlFor="proposal-change-value"
              className="flex items-center gap-2.5 text-sm font-medium text-white cursor-pointer"
            >
              <input
                id="proposal-change-value"
                type="checkbox"
                checked={changeValue}
                onChange={(e) => {
                  setChangeValue(e.target.checked);
                  setFormError(null);
                }}
                className="h-4 w-4 rounded border-white/25 bg-[#050606] accent-[#B7FF3C] focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
              />
              <span>Modify feature value</span>
            </label>

            {changeValue && (
              <div className="pl-6 space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <label htmlFor="proposal-value-type" className="text-xs text-[#A6AEA9]">
                    Value Type
                  </label>
                  <select
                    id="proposal-value-type"
                    value={valueKind}
                    onChange={(e) => {
                      setValueKind(e.target.value as ValueEditorKind);
                      setFormError(null);
                    }}
                    className="rounded-lg border border-white/12 bg-[#0B0E0D] px-3 py-1.5 text-xs text-white focus:border-[#B7FF3C] focus:outline-none"
                  >
                    <option value="boolean">Boolean (true / false)</option>
                    <option value="number">Number (including 0)</option>
                    <option value="string">String (allows empty &quot;&quot;)</option>
                    <option value="json">JSON (Object / Array)</option>
                    <option value="null">Null (explicit null)</option>
                  </select>
                </div>

                {valueKind === "boolean" && (
                  <div className="space-y-1.5">
                    <span className="block text-xs text-[#A6AEA9]">Proposed Boolean Value</span>
                    <div className="flex gap-2" role="radiogroup" aria-label="Proposed boolean value">
                      <button
                        type="button"
                        role="radio"
                        aria-checked={booleanInput === true}
                        onClick={() => {
                          setBooleanInput(true);
                          setFormError(null);
                        }}
                        className={`rounded-lg border px-3 py-1.5 font-mono text-xs cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                          booleanInput === true
                            ? "border-[#B7FF3C]/50 bg-[#B7FF3C]/15 text-[#B7FF3C]"
                            : "border-white/10 bg-[#0B0E0D] text-[#A6AEA9]"
                        }`}
                      >
                        true
                      </button>
                      <button
                        type="button"
                        role="radio"
                        aria-checked={booleanInput === false}
                        onClick={() => {
                          setBooleanInput(false);
                          setFormError(null);
                        }}
                        className={`rounded-lg border px-3 py-1.5 font-mono text-xs cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C] ${
                          booleanInput === false
                            ? "border-[#B7FF3C]/50 bg-[#B7FF3C]/15 text-[#B7FF3C]"
                            : "border-white/10 bg-[#0B0E0D] text-[#A6AEA9]"
                        }`}
                      >
                        false
                      </button>
                    </div>
                  </div>
                )}

                {valueKind === "number" && (
                  <div className="space-y-1.5">
                    <label htmlFor="proposal-number-value" className="block text-xs text-[#A6AEA9]">
                      Proposed Number Value
                    </label>
                    <input
                      id="proposal-number-value"
                      type="text"
                      inputMode="decimal"
                      value={numberInput}
                      onChange={(e) => {
                        setNumberInput(e.target.value);
                        setFormError(null);
                      }}
                      placeholder="0"
                      className="w-full rounded-lg border border-white/12 bg-[#0B0E0D] px-3 py-2 font-mono text-xs text-white focus:border-[#B7FF3C] focus:outline-none"
                    />
                  </div>
                )}

                {valueKind === "string" && (
                  <div className="space-y-1.5">
                    <label htmlFor="proposal-string-value" className="block text-xs text-[#A6AEA9]">
                      Proposed String Value (leave empty for &quot;&quot;)
                    </label>
                    <textarea
                      id="proposal-string-value"
                      rows={2}
                      value={stringInput}
                      onChange={(e) => {
                        setStringInput(e.target.value);
                        setFormError(null);
                      }}
                      placeholder='Leave blank for empty string ""'
                      className="w-full rounded-lg border border-white/12 bg-[#0B0E0D] px-3 py-2 font-mono text-xs text-white focus:border-[#B7FF3C] focus:outline-none"
                    />
                  </div>
                )}

                {valueKind === "json" && (
                  <div className="space-y-1.5">
                    <label htmlFor="proposal-json-value" className="block text-xs text-[#A6AEA9]">
                      Proposed JSON Payload
                    </label>
                    <textarea
                      id="proposal-json-value"
                      rows={4}
                      value={jsonInput}
                      onChange={(e) => {
                        setJsonInput(e.target.value);
                        setFormError(null);
                      }}
                      className="w-full rounded-lg border border-white/12 bg-[#0B0E0D] px-3 py-2 font-mono text-xs text-white focus:border-[#B7FF3C] focus:outline-none"
                    />
                  </div>
                )}

                {valueKind === "null" && (
                  <div className="rounded-lg border border-white/10 bg-[#0B0E0D] px-3 py-2 font-mono text-xs text-[#A6AEA9]">
                    Explicit value: <span className="text-white">null</span>
                  </div>
                )}

                {/* Byte counter + inline value validation */}
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono">
                  <span
                    className={
                      parsedValueState.bytes > MAX_PROPOSED_VALUE_BYTES
                        ? "text-[#FF786E]"
                        : "text-[#A6AEA9]"
                    }
                  >
                    Serialized size: {parsedValueState.bytes.toLocaleString()} /{" "}
                    {MAX_PROPOSED_VALUE_BYTES.toLocaleString()} bytes (16 KB max)
                  </span>
                  {!parsedValueState.ok && parsedValueState.error && (
                    <span className="text-[#FF786E]" role="status">
                      {parsedValueState.error}
                    </span>
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Reason & Requester */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="sm:col-span-2 space-y-1.5">
              <label htmlFor="proposal-reason" className="block text-xs font-medium text-white">
                Change Reason <span className="text-[#FF786E]">*</span>
              </label>
              <textarea
                id="proposal-reason"
                rows={2}
                value={reason}
                onChange={(e) => {
                  setReason(e.target.value);
                  setFormError(null);
                }}
                placeholder="Explain why this Flagsmith change is needed..."
                className="w-full rounded-xl border border-white/12 bg-[#050606] px-3.5 py-2 text-xs text-white placeholder:text-[#A6AEA9]/60 focus:border-[#B7FF3C] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="proposal-requested-by" className="block text-xs font-medium text-white">
                Requested By <span className="text-[#FF786E]">*</span>
              </label>
              <input
                id="proposal-requested-by"
                type="text"
                value={requestedBy}
                onChange={(e) => {
                  setRequestedBy(e.target.value);
                  setFormError(null);
                }}
                placeholder="operator"
                className="w-full rounded-xl border border-white/12 bg-[#050606] px-3.5 py-2 text-xs text-white placeholder:text-[#A6AEA9]/60 focus:border-[#B7FF3C] focus:outline-none"
              />
            </div>
          </div>

          {/* AI Assessment Preference */}
          <label
            htmlFor="proposal-include-ai"
            className="flex items-start gap-2.5 rounded-xl border border-white/10 bg-[#050606]/60 px-3.5 py-2.5 text-xs text-[#A6AEA9] cursor-pointer"
          >
            <input
              id="proposal-include-ai"
              type="checkbox"
              checked={includeAiExplanation}
              onChange={(e) => setIncludeAiExplanation(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-white/25 bg-[#050606] accent-[#B7FF3C] focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
            />
            <span>
              Include advisory AI impact &amp; rollback assessment (falls back to deterministic analysis if AI is unavailable; never alters risk or validation rules).
            </span>
          </label>

          {/* Error Banner */}
          {formError && (
            <div
              role="alert"
              className="rounded-xl border border-[#FF786E]/45 bg-[#FF786E]/12 px-4 py-3 text-xs text-[#FF786E] flex items-start gap-2.5"
            >
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{formError}</span>
            </div>
          )}

          {/* Footer Actions */}
          <div className="flex flex-wrap items-center justify-end gap-3 pt-2 border-t border-white/10">
            <button
              type="button"
              disabled={submitting}
              onClick={onClose}
              className="rounded-xl border border-white/12 bg-[#111613] px-4 py-2 text-xs font-medium text-white hover:border-white/25 disabled:opacity-50 cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || !canProposeInCurrentMode}
              className="inline-flex items-center gap-2 rounded-xl bg-[#B7FF3C] px-4 py-2 text-xs font-semibold text-[#050606] hover:bg-[#8DDB27] disabled:opacity-50 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-[#B7FF3C]"
            >
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              {submitting ? "Submitting Proposal..." : "Submit Change Proposal"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
