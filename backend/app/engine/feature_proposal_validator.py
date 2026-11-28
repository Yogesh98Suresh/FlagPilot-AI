"""Deterministic validation and environment-aware risk scoring for Feature Flag Change Proposals."""

from __future__ import annotations

import json
import re
from typing import Any

from app.schemas.api_schemas import (
    FeatureProposalBaseline,
    FeatureProposalCreateRequest,
    FeatureProposalValidationResult,
    RiskLevel,
)

MAX_PROPOSED_VALUE_BYTES = 16 * 1024  # 16 KB
_LARGE_PAYLOAD_WARNING_BYTES = 2 * 1024

_PROD_ENV_PATTERN = re.compile(r"(^|[\W_])(prod|production|live)([\W_]|$)", re.IGNORECASE)
_STAGING_ENV_PATTERN = re.compile(
    r"(^|[\W_])(stag|staging|stg|uat|qa|preprod|canary)([\W_]|$)", re.IGNORECASE
)


def _strict_json_equal(a: Any, b: Any) -> bool:
    """Compare two JSON-compatible values without treating False==0 or True==1."""
    if type(a) is not type(b):
        # Treat int/float equivalence only when neither is bool, if exact numeric value matches
        if isinstance(a, (int, float)) and not isinstance(a, bool) and isinstance(b, (int, float)) and not isinstance(b, bool):
            return a == b
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_strict_json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_strict_json_equal(a[k], b[k]) for k in a)
    return a == b


def _classify_environment_tier(baseline: FeatureProposalBaseline) -> tuple[str, str]:
    """Return ('production'|'staging'|'development', display_label)."""
    label = (baseline.environment_name or baseline.environment_key or "unknown").strip()
    if _PROD_ENV_PATTERN.search(label):
        return "production", label
    if _STAGING_ENV_PATTERN.search(label):
        return "staging", label
    return "development", label


def _max_risk(current: RiskLevel, candidate: RiskLevel) -> RiskLevel:
    order = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3, "UNKNOWN": 0}
    return candidate if order[candidate] > order[current] else current


def validate_and_score_feature_proposal(
    req: FeatureProposalCreateRequest,
    baseline: FeatureProposalBaseline,
) -> FeatureProposalValidationResult:
    """Validate proposed feature state/value edits against live Flagsmith baseline and assign risk."""
    errors: list[str] = []
    warnings: list[str] = list(baseline.warnings)
    risk_factors: list[str] = []
    risk_level: RiskLevel = "LOW"

    if not req.reason.strip():
        errors.append("Proposal reason must not be blank.")

    if not req.change_enabled and not req.change_value:
        errors.append("Proposal must select at least one change (enabled state or feature value).")

    # Enabled-state validation & diff
    has_enabled_change = False
    effective_proposed_enabled = baseline.enabled
    if req.change_enabled:
        if req.proposed_enabled is None:
            errors.append("proposed_enabled must be true or false when change_enabled is true.")
        else:
            effective_proposed_enabled = req.proposed_enabled
            if baseline.enabled is None:
                has_enabled_change = True
                warnings.append(
                    "Current environment enabled state is unavailable in Flagsmith; baseline diff is partial."
                )
            elif req.proposed_enabled is not baseline.enabled:
                has_enabled_change = True
            else:
                warnings.append(
                    f"Requested enabled state ({req.proposed_enabled}) already matches the live baseline."
                )

    # Value serialization, size limit & diff
    has_value_change = False
    effective_proposed_value = baseline.value
    serialized_bytes = 0
    if req.change_value:
        try:
            serialized = json.dumps(req.proposed_value, ensure_ascii=False, allow_nan=False)
            serialized_bytes = len(serialized.encode("utf-8"))
        except (TypeError, ValueError):
            errors.append("Proposed feature value must be valid JSON (NaN/Infinity/non-serializable objects disallowed).")
            serialized_bytes = 0
        else:
            if serialized_bytes > MAX_PROPOSED_VALUE_BYTES:
                errors.append(
                    f"Proposed feature value exceeds the {MAX_PROPOSED_VALUE_BYTES} byte (16 KB) limit "
                    f"({serialized_bytes} bytes)."
                )
            else:
                effective_proposed_value = req.proposed_value
                if baseline.feature_state_id is None and baseline.value is None and req.proposed_value is None:
                    has_value_change = True
                    warnings.append(
                        "Current environment feature state is unavailable; proposing explicit null value against an unknown baseline."
                    )
                elif not _strict_json_equal(req.proposed_value, baseline.value):
                    has_value_change = True
                else:
                    warnings.append(
                        "Requested feature value matches the live baseline value."
                    )

                if serialized_bytes > _LARGE_PAYLOAD_WARNING_BYTES:
                    warnings.append(
                        f"Proposed feature value is large ({serialized_bytes} bytes); verify SDK payload limits."
                    )

                if (
                    baseline.value is not None
                    and req.proposed_value is not None
                    and type(req.proposed_value) is not type(baseline.value)
                    and not (
                        isinstance(req.proposed_value, (int, float))
                        and not isinstance(req.proposed_value, bool)
                        and isinstance(baseline.value, (int, float))
                        and not isinstance(baseline.value, bool)
                    )
                ):
                    warnings.append(
                        f"Proposed value type ({type(req.proposed_value).__name__}) differs from current baseline type "
                        f"({type(baseline.value).__name__})."
                    )

    # No-op check (when request flags were provided but produce zero effective delta)
    if (req.change_enabled or req.change_value) and not errors and not has_enabled_change and not has_value_change:
        errors.append(
            "No-op proposal rejected: proposed enabled state and value match the current live Flagsmith configuration."
        )

    # Feature type safety checks (STANDARD vs MULTIVARIATE)
    feature_type = (baseline.feature_type or "").strip().upper()
    if feature_type == "MULTIVARIATE":
        if req.change_value:
            warnings.append(
                "MULTIVARIATE feature: editing scalar feature value only modifies the default/control fallback and does "
                "not update multivariate option weights."
            )
            if baseline.multivariate_options:
                risk_factors.append(
                    f"Feature has {len(baseline.multivariate_options)} multivariate option(s) whose traffic splits are not modified directly."
                )
        if req.change_enabled:
            warnings.append(
                "MULTIVARIATE feature: toggling enabled affects variant evaluation across the entire target environment."
            )
        risk_factors.append("Target feature uses MULTIVARIATE evaluation.")
    elif feature_type == "STANDARD" or not feature_type:
        if not feature_type:
            warnings.append("Feature type was omitted by Flagsmith; validated using STANDARD value rules.")

    # Environment-aware deterministic risk scoring
    env_tier, env_label = _classify_environment_tier(baseline)
    if env_tier == "production":
        risk_level = _max_risk(risk_level, "HIGH")
        risk_factors.append(f"Target environment '{env_label}' is classified as Production.")
        if feature_type == "MULTIVARIATE":
            risk_level = _max_risk(risk_level, "CRITICAL")
            risk_factors.append(
                "Modifying a MULTIVARIATE feature in Production carries CRITICAL blast-radius and experiment-skew risk."
            )
        elif has_enabled_change and req.proposed_enabled is False and baseline.enabled is True:
            risk_factors.append("Disabling a currently active flag in Production.")
        elif has_enabled_change and req.proposed_enabled is True and baseline.enabled is False:
            risk_factors.append("Enabling a currently disabled flag in Production.")
    elif env_tier == "staging":
        risk_level = _max_risk(risk_level, "MEDIUM")
        risk_factors.append(f"Target environment '{env_label}' is classified as Staging/Pre-production.")
        if feature_type == "MULTIVARIATE":
            risk_level = _max_risk(risk_level, "HIGH")
            risk_factors.append("Modifying a MULTIVARIATE feature in Staging may affect pre-release tests.")
    else:
        risk_factors.append(f"Target environment '{env_label}' is classified as non-production ({env_tier}).")
        if feature_type == "MULTIVARIATE" or serialized_bytes > _LARGE_PAYLOAD_WARNING_BYTES or baseline.enabled is None:
            risk_level = _max_risk(risk_level, "MEDIUM")

    if baseline.feature_state_id is None:
        risk_level = _max_risk(risk_level, "MEDIUM")
        risk_factors.append("Environment feature_state_id is missing; baseline state could not be fully confirmed.")

    if has_enabled_change and has_value_change:
        risk_factors.append("Proposal modifies both enabled state and feature value simultaneously.")

    is_valid = len(errors) == 0
    if not is_valid:
        validation_status = "invalid"
    elif warnings:
        validation_status = "warning"
    else:
        validation_status = "valid"

    return FeatureProposalValidationResult(
        is_valid=is_valid,
        validation_status=validation_status,
        messages=errors if not is_valid else warnings,
        warnings=warnings,
        risk_level=risk_level,
        risk_factors=risk_factors,
        has_enabled_change=has_enabled_change,
        has_value_change=has_value_change,
        effective_proposed_enabled=effective_proposed_enabled,
        effective_proposed_value=effective_proposed_value,
        serialized_value_bytes=serialized_bytes,
    )
