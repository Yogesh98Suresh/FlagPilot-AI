"""Dynamic Gemini Developer API model discovery, filtering, prioritization, and TTL caching."""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import Settings

GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# Non-text or specialized models that must be excluded even if generateContent appears.
_EXCLUDED_SUBSTRINGS = (
    "embedding",
    "embed-",
    "aqa",
    "imagen",
    "veo",
    "-tts",
    "tts-",
    "native-audio",
    "audio-only",
    "image-only",
    "-image",
    "image-generation",
    "lyria",
    "robotics",
    "computer-use",
    "bison",
    "gecko",
    "learnlm",
    "gemma",
)

_NON_STABLE_MARKERS = ("preview", "exp", "experimental", "alpha", "beta")


@dataclass(frozen=True)
class DiscoveredGeminiModel:
    name: str
    raw_name: str
    display_name: str
    is_stable: bool
    tier: str  # primary | flash | flash_lite | other_text
    version_tuple: tuple[int, ...] = ()


@dataclass
class CatalogueResult:
    models: list[DiscoveredGeminiModel]
    from_cache: bool
    error_category: str | None = None
    error_message: str | None = None
    cache_expires_in_seconds: int = 0


@dataclass
class _CacheEntry:
    models: list[DiscoveredGeminiModel]
    expires_at: float


@dataclass
class _AIRuntimeTracker:
    last_successful_model: str | None = None
    current_status: str = "unconfigured"
    deterministic_fallback_active: bool = True
    last_error_category: str | None = None
    last_updated_at: str | None = None


_CATALOGUE_CACHE: dict[str, _CacheEntry] = {}
_RUNTIME_TRACKER = _AIRuntimeTracker()


def clear_gemini_cache_and_runtime() -> None:
    """Clear cached model catalogues and runtime telemetry (primarily for tests)."""
    _CATALOGUE_CACHE.clear()
    _RUNTIME_TRACKER.last_successful_model = None
    _RUNTIME_TRACKER.current_status = "unconfigured"
    _RUNTIME_TRACKER.deterministic_fallback_active = True
    _RUNTIME_TRACKER.last_error_category = None
    _RUNTIME_TRACKER.last_updated_at = None


def record_ai_runtime_outcome(
    *,
    status: str,
    actual_model: str | None,
    error_category: str | None,
) -> None:
    if status == "generated" and actual_model:
        _RUNTIME_TRACKER.last_successful_model = actual_model
        _RUNTIME_TRACKER.current_status = "operational"
        _RUNTIME_TRACKER.deterministic_fallback_active = False
        _RUNTIME_TRACKER.last_error_category = None
    elif status == "fallback_deterministic":
        _RUNTIME_TRACKER.current_status = "fallback_deterministic"
        _RUNTIME_TRACKER.deterministic_fallback_active = True
        _RUNTIME_TRACKER.last_error_category = error_category
    else:
        _RUNTIME_TRACKER.current_status = "unavailable"
        _RUNTIME_TRACKER.deterministic_fallback_active = True
        _RUNTIME_TRACKER.last_error_category = error_category
    _RUNTIME_TRACKER.last_updated_at = datetime.now(timezone.utc).isoformat()


def get_ai_runtime_status(settings: Settings) -> dict[str, Any]:
    if settings.ai_provider == "none" or not settings.has_ai_credentials:
        return {
            "last_successful_model": _RUNTIME_TRACKER.last_successful_model,
            "current_status": "not_configured",
            "deterministic_fallback_active": True,
            "last_error_category": None,
            "last_updated_at": _RUNTIME_TRACKER.last_updated_at,
        }
    if _RUNTIME_TRACKER.last_updated_at is None:
        return {
            "last_successful_model": None,
            "current_status": "configured_ready",
            "deterministic_fallback_active": False,
            "last_error_category": None,
            "last_updated_at": None,
        }
    return {
        "last_successful_model": _RUNTIME_TRACKER.last_successful_model,
        "current_status": _RUNTIME_TRACKER.current_status,
        "deterministic_fallback_active": _RUNTIME_TRACKER.deterministic_fallback_active,
        "last_error_category": _RUNTIME_TRACKER.last_error_category,
        "last_updated_at": _RUNTIME_TRACKER.last_updated_at,
    }


def normalize_model_name(name: str) -> str:
    """Normalize 'models/gemini-2.5-flash' or 'gemini-2.5-flash' -> 'gemini-2.5-flash'."""
    cleaned = (name or "").strip()
    if cleaned.startswith("models/"):
        cleaned = cleaned[len("models/") :]
    return cleaned


def _extract_version_tuple(model_name: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", model_name)
    return tuple(int(n) for n in nums[:3]) if nums else (0,)


def _is_stable_model(model_name: str) -> bool:
    tokens = re.split(r"[-_.]", model_name.lower())
    if any(marker in tokens for marker in _NON_STABLE_MARKERS):
        return False
    return not ("-exp" in model_name.lower() or "preview" in model_name.lower())


def is_compatible_text_model(entry: dict[str, Any]) -> bool:
    """Return True if a Gemini API model entry supports text generateContent cleanly."""
    raw_name = str(entry.get("name") or "")
    norm = normalize_model_name(raw_name).lower()
    if not norm or "gemini" not in norm:
        return False

    methods = entry.get("supportedGenerationMethods") or []
    if not isinstance(methods, list) or "generateContent" not in methods:
        return False

    if any(bad in norm for bad in _EXCLUDED_SUBSTRINGS):
        return False

    display_lower = str(entry.get("displayName") or "").lower()
    desc_lower = str(entry.get("description") or "").lower()
    combined_meta = f"{display_lower} {desc_lower}"
    if any(
        phrase in combined_meta
        for phrase in ("text-to-speech", "audio-only", "image generation only", "embedding")
    ):
        return False

    return True


def _classify_tier(model_name: str) -> str:
    lower = model_name.lower()
    if "flash-lite" in lower or "flash_lite" in lower:
        return "flash_lite"
    if "flash" in lower:
        return "flash"
    return "other_text"


def select_candidate_models(
    discovered: list[DiscoveredGeminiModel],
    primary_model: str,
    allow_fallback: bool = True,
    max_candidates: int = 4,
) -> list[DiscoveredGeminiModel]:
    """Order compatible Gemini models by priority:

    1. Configured primary model (if discovered and compatible)
    2. Other compatible stable Flash models
    3. Compatible Flash Lite models (stable preferred)
    4. Other suitable text-generation models (stable preferred)
    """
    norm_primary = normalize_model_name(primary_model)
    deduped: dict[str, DiscoveredGeminiModel] = {}
    for m in discovered:
        if m.name not in deduped:
            deduped[m.name] = m

    candidates: list[DiscoveredGeminiModel] = []
    if norm_primary and norm_primary in deduped:
        p = deduped[norm_primary]
        candidates.append(
            DiscoveredGeminiModel(
                name=p.name,
                raw_name=p.raw_name,
                display_name=p.display_name,
                is_stable=p.is_stable,
                tier="primary",
                version_tuple=p.version_tuple,
            )
        )

    if not allow_fallback:
        return candidates[:1]

    remaining = [m for name, m in deduped.items() if name != norm_primary]

    def sort_key(m: DiscoveredGeminiModel) -> tuple[int, int, tuple[int, ...], str]:
        stability_rank = 0 if m.is_stable else 1
        tier_rank = {"flash": 0, "flash_lite": 1, "other_text": 2}.get(m.tier, 3)
        # Negate version digits so newer versions sort first
        neg_ver = tuple(-v for v in m.version_tuple)
        return (stability_rank, tier_rank, neg_ver, m.name)

    remaining.sort(key=sort_key)
    candidates.extend(remaining)
    return candidates[: max(1, max_candidates)]


def _cache_key(api_key: str) -> str:
    digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]
    return f"{GEMINI_MODELS_URL}:{digest}"


async def discover_gemini_models(
    settings: Settings,
    *,
    force_refresh: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> CatalogueResult:
    """Fetch and cache compatible text-generation Gemini models from Google API."""
    api_key = settings.gemini_api_key.get_secret_value().strip()
    if not api_key:
        return CatalogueResult(
            models=[],
            from_cache=False,
            error_category="missing_api_key",
            error_message="Gemini API key is not configured.",
        )

    ttl = max(0, int(settings.gemini_catalogue_cache_ttl_seconds))
    key = _cache_key(api_key)
    now = time.monotonic()

    if not force_refresh and ttl > 0 and key in _CATALOGUE_CACHE:
        entry = _CATALOGUE_CACHE[key]
        if entry.expires_at > now:
            return CatalogueResult(
                models=list(entry.models),
                from_cache=True,
                cache_expires_in_seconds=max(0, int(entry.expires_at - now)),
            )

    try:
        async with httpx.AsyncClient(
            timeout=min(settings.ai_timeout_seconds, 12.0),
            transport=transport,
        ) as client:
            resp = await client.get(GEMINI_MODELS_URL, headers={"x-goog-api-key": api_key})
    except httpx.TimeoutException:
        return CatalogueResult(
            models=[],
            from_cache=False,
            error_category="catalogue_timeout",
            error_message="Gemini model catalogue request timed out.",
        )
    except httpx.RequestError as exc:
        return CatalogueResult(
            models=[],
            from_cache=False,
            error_category="catalogue_network_error",
            error_message=f"Network error querying Gemini catalogue ({exc.__class__.__name__}).",
        )

    if resp.status_code in (401, 403):
        return CatalogueResult(
            models=[],
            from_cache=False,
            error_category="auth_error",
            error_message=f"Gemini rejected the configured API key (HTTP {resp.status_code}).",
        )
    if resp.status_code == 400:
        return CatalogueResult(
            models=[],
            from_cache=False,
            error_category="invalid_request_or_key",
            error_message="Gemini catalogue rejected the request (HTTP 400).",
        )
    if resp.status_code == 429:
        return CatalogueResult(
            models=[],
            from_cache=False,
            error_category="rate_limited",
            error_message="Gemini catalogue request was rate-limited (HTTP 429).",
        )
    if resp.status_code >= 500:
        return CatalogueResult(
            models=[],
            from_cache=False,
            error_category="server_error",
            error_message=f"Gemini catalogue service error (HTTP {resp.status_code}).",
        )
    if resp.status_code >= 400:
        return CatalogueResult(
            models=[],
            from_cache=False,
            error_category="catalogue_error",
            error_message=f"Gemini catalogue returned HTTP {resp.status_code}.",
        )

    try:
        payload = resp.json()
    except ValueError:
        return CatalogueResult(
            models=[],
            from_cache=False,
            error_category="catalogue_invalid_json",
            error_message="Gemini catalogue returned invalid JSON.",
        )

    raw_models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(raw_models, list):
        return CatalogueResult(
            models=[],
            from_cache=False,
            error_category="empty_catalogue",
            error_message="Gemini catalogue returned no models list.",
        )

    compatible: list[DiscoveredGeminiModel] = []
    for entry in raw_models:
        if not isinstance(entry, dict) or not is_compatible_text_model(entry):
            continue
        raw_name = str(entry.get("name") or "")
        norm = normalize_model_name(raw_name)
        compatible.append(
            DiscoveredGeminiModel(
                name=norm,
                raw_name=raw_name,
                display_name=str(entry.get("displayName") or norm),
                is_stable=_is_stable_model(norm),
                tier=_classify_tier(norm),
                version_tuple=_extract_version_tuple(norm),
            )
        )

    if ttl > 0:
        _CATALOGUE_CACHE[key] = _CacheEntry(models=list(compatible), expires_at=now + ttl)

    return CatalogueResult(
        models=compatible,
        from_cache=False,
        error_category="empty_catalogue" if not compatible else None,
        error_message="No compatible text-generation models found in Gemini catalogue." if not compatible else None,
        cache_expires_in_seconds=ttl,
    )
