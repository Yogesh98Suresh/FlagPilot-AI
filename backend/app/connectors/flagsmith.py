"""Official Flagsmith Management API v1 async client with resilient error handling."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from app.core.config import Settings
from app.schemas.api_schemas import (
    ConnectionTestResponse,
    ExperimentDetail,
    ExperimentSummary,
    FeatureProposalBaseline,
    FeatureSummary,
    MetricSummary,
    VariantSummary,
)


class FlagsmithConnectorError(Exception):
    """Structured error raised by FlagsmithConnector."""

    def __init__(self, code: str, message: str, status_code: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass
class FlagsmithBundle:
    """Raw & normalized Flagsmith objects collected for an experiment investigation."""

    experiment_detail: ExperimentDetail
    raw_experiment: dict[str, Any] = field(default_factory=dict)
    raw_results: dict[str, Any] | list[Any] | None = None
    raw_exposures: dict[str, Any] | list[Any] | None = None
    raw_feature: dict[str, Any] | None = None
    raw_feature_states: list[dict[str, Any]] = field(default_factory=list)
    raw_versions: list[dict[str, Any]] = field(default_factory=list)
    raw_audit_logs: list[dict[str, Any]] = field(default_factory=list)
    endpoints_queried: list[str] = field(default_factory=list)
    retrieved_sources: list[str] = field(default_factory=list)
    unavailable_sources: list[str] = field(default_factory=list)


class FlagsmithConnector:
    """Async client for Flagsmith Management API v1.

    Uses official Management API paths:
    - GET /organisations/
    - GET /projects/
    - GET /environments/{environment_api_key}/
    - GET /environments/{environment_api_key}/experiments/
    - GET /environments/{environment_api_key}/experiments/{id}/
    - GET /environments/{environment_api_key}/experiments/{id}/results/
    - GET /environments/{environment_api_key}/experiments/{id}/exposures/
    - POST /environments/{environment_api_key}/experiments/{id}/pause/
    - POST /environments/{environment_api_key}/experiments/{id}/complete/
    - GET /projects/{project_id}/features/{feature_id}/
    - GET /environments/{environment_api_key}/featurestates/
    - GET /environments/{environment_id}/features/{feature_id}/versions/
    - GET /audit/
    """

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.base_url = settings.flagsmith_api_url.rstrip("/")
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        token = self.settings.flagsmith_api_token.get_secret_value().strip()
        return {
            "Authorization": f"Api-Key {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            headers=self._headers(),
            timeout=self.settings.flagsmith_timeout_seconds,
            transport=self.transport,
        )

    async def _request(
        self,
        client: httpx.AsyncClient,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        allow_not_found: bool = False,
    ) -> tuple[int, Any]:
        try:
            resp = await client.request(method, path, params=params)
        except httpx.TimeoutException as exc:
            raise FlagsmithConnectorError(
                "network_error",
                f"Flagsmith request timed out after {self.settings.flagsmith_timeout_seconds}s on {path}.",
            ) from exc
        except httpx.RequestError as exc:
            raise FlagsmithConnectorError(
                "network_error",
                f"Network error contacting Flagsmith at {self.base_url}{path}: {exc.__class__.__name__}.",
            ) from exc

        if resp.status_code == 401:
            raise FlagsmithConnectorError(
                "auth_failed",
                "Flagsmith rejected the Organisation API token (401 Unauthorized).",
                status_code=401,
            )
        if resp.status_code == 403:
            raise FlagsmithConnectorError(
                "permission_denied",
                f"Flagsmith token lacks permission for {path} (403 Forbidden).",
                status_code=403,
            )
        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After", "unknown")
            raise FlagsmithConnectorError(
                "rate_limited",
                f"Flagsmith rate limit reached (429 Too Many Requests; Retry-After={retry_after}).",
                status_code=429,
            )
        if resp.status_code == 404 and allow_not_found:
            return 404, None
        if resp.status_code >= 400:
            raise FlagsmithConnectorError(
                "api_error",
                f"Flagsmith returned HTTP {resp.status_code} on {path}.",
                status_code=resp.status_code,
            )

        if not resp.content:
            return resp.status_code, None
        try:
            return resp.status_code, resp.json()
        except ValueError:
            return resp.status_code, {"raw_text": resp.text[:500]}

    @staticmethod
    def _extract_results_list(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [x for x in payload if isinstance(x, dict)]
        if isinstance(payload, dict) and isinstance(payload.get("results"), list):
            return [x for x in payload["results"] if isinstance(x, dict)]
        return []

    def _resolve_next_page_url(self, next_url: Any, current_url: str) -> tuple[str | None, str | None]:
        """Validate and resolve a pagination `next` link against the configured Flagsmith origin."""
        if next_url is None:
            return None, None
        if not isinstance(next_url, str):
            return None, "Ignored malformed non-string pagination link."

        cleaned = next_url.strip()
        if not cleaned:
            return None, None

        base_parts = urlsplit(self.base_url)
        candidate_parts = urlsplit(cleaned)

        if candidate_parts.scheme or candidate_parts.netloc:
            if (
                candidate_parts.scheme.lower() != base_parts.scheme.lower()
                or candidate_parts.netloc.lower() != base_parts.netloc.lower()
            ):
                return None, "Rejected pagination link pointing outside the configured Flagsmith origin."
            normalized = urlunsplit(
                (
                    base_parts.scheme,
                    base_parts.netloc,
                    candidate_parts.path,
                    candidate_parts.query,
                    "",
                )
            )
            return normalized, None

        resolved = urljoin(current_url, cleaned)
        resolved_parts = urlsplit(resolved)
        if (
            resolved_parts.scheme.lower() != base_parts.scheme.lower()
            or resolved_parts.netloc.lower() != base_parts.netloc.lower()
        ):
            return None, "Rejected pagination link pointing outside the configured Flagsmith origin."

        normalized = urlunsplit(
            (
                base_parts.scheme,
                base_parts.netloc,
                resolved_parts.path,
                resolved_parts.query,
                "",
            )
        )
        return normalized, None

    async def _fetch_paginated_list(
        self,
        client: httpx.AsyncClient,
        initial_path: str,
        label: str,
        max_pages: int = 100,
    ) -> tuple[int, list[dict[str, Any]], list[str]]:
        """Retrieve all pages from a read-only Flagsmith GET list endpoint safely."""
        base_with_slash = self.base_url.rstrip("/") + "/"
        current_target = urljoin(base_with_slash, initial_path.lstrip("/"))
        visited_urls: set[str] = set()
        items: list[dict[str, Any]] = []
        warnings: list[str] = []

        for page_num in range(max_pages):
            if current_target in visited_urls:
                warnings.append(f"Stopped pagination for {label}: repeated pagination URL detected.")
                break
            visited_urls.add(current_target)

            status_code, payload = await self._request(
                client, "GET", current_target, allow_not_found=True
            )
            if page_num == 0 and (status_code == 404 or payload is None):
                return status_code, [], warnings
            if page_num > 0 and (status_code == 404 or payload is None):
                warnings.append(f"Stopped pagination for {label}: subsequent page returned HTTP {status_code}.")
                break

            if isinstance(payload, list):
                items.extend(self._extract_results_list(payload))
                break

            if isinstance(payload, dict):
                if "results" in payload and not isinstance(payload.get("results"), list):
                    warnings.append(f"Malformed paginated results payload for {label}.")
                    break
                items.extend(self._extract_results_list(payload))
                resolved_next, next_warning = self._resolve_next_page_url(
                    payload.get("next"), current_target
                )
                if next_warning:
                    warnings.append(f"{label}: {next_warning}")
                    break
                if resolved_next is None:
                    break
                if resolved_next in visited_urls:
                    warnings.append(f"Stopped pagination for {label}: repeated pagination URL detected.")
                    break
                current_target = resolved_next
            else:
                warnings.append(f"Unexpected payload format while paginating {label}.")
                break
        else:
            warnings.append(f"Stopped pagination for {label} after reaching safety cap ({max_pages} pages).")

        return 200, items, warnings

    async def test_connection(
        self,
        environment_api_key: str | None = None,
        project_id: str | None = None,
    ) -> ConnectionTestResponse:
        if not self.settings.has_flagsmith_token:
            return ConnectionTestResponse(
                connected=False,
                mode="unconfigured",
                status="unconfigured",
                message="FLAGSMITH_API_TOKEN is not configured in backend environment.",
            )

        env_key = (environment_api_key or self.settings.flagsmith_environment_api_key).strip()
        proj_id = (project_id or self.settings.flagsmith_project_id).strip()

        try:
            async with self._client() as client:
                _, org_data = await self._request(client, "GET", "/organisations/")
                orgs = self._extract_results_list(org_data)

                projects_count: int | None = None
                try:
                    _, proj_data = await self._request(client, "GET", "/projects/", allow_not_found=True)
                    if proj_data is not None:
                        projects_count = len(self._extract_results_list(proj_data))
                except FlagsmithConnectorError:
                    projects_count = None

                envs_checked: list[str] = []
                details: dict[str, Any] = {"api_url": self.base_url}
                if proj_id:
                    details["project_id"] = proj_id

                if env_key:
                    status_code, env_data = await self._request(
                        client,
                        "GET",
                        f"/environments/{env_key}/",
                        allow_not_found=True,
                    )
                    if status_code == 200 and isinstance(env_data, dict):
                        envs_checked.append(env_data.get("name") or env_key)
                        details["environment_name"] = env_data.get("name")
                        details["use_v2_feature_versioning"] = env_data.get("use_v2_feature_versioning")
                    else:
                        details["environment_warning"] = f"Environment {env_key} returned HTTP {status_code}."

                return ConnectionTestResponse(
                    connected=True,
                    mode="live",
                    status="connected",
                    message="Connected to Flagsmith Management API.",
                    organisations_count=len(orgs),
                    projects_count=projects_count,
                    environments_checked=envs_checked,
                    details=details,
                )
        except FlagsmithConnectorError as exc:
            status_map = {
                "auth_failed": "auth_failed",
                "permission_denied": "permission_denied",
                "rate_limited": "rate_limited",
                "network_error": "network_error",
            }
            return ConnectionTestResponse(
                connected=False,
                mode="live",
                status=status_map.get(exc.code, "network_error"),  # type: ignore[arg-type]
                message=exc.message,
                details={"api_url": self.base_url, "http_status": exc.status_code},
            )

    async def discover_environments(self, project_id: str | None = None) -> list[dict[str, Any]]:
        """Return candidate Flagsmith environments from configured key or project listing."""
        env_key = self.settings.flagsmith_environment_api_key.strip()
        proj_id = (project_id or self.settings.flagsmith_project_id).strip()
        async with self._client() as client:
            if env_key:
                status_code, data = await self._request(
                    client, "GET", f"/environments/{env_key}/", allow_not_found=True
                )
                if status_code == 200 and isinstance(data, dict):
                    return [data]
                return [{"api_key": env_key, "name": env_key}]

            params = {"project": proj_id} if proj_id else None
            status_code, data = await self._request(
                client, "GET", "/environments/", params=params, allow_not_found=True
            )
            if status_code == 200:
                return self._extract_results_list(data)
            return []

    async def list_experiments(self, environment_key: str | None = None) -> tuple[list[ExperimentSummary], list[str]]:
        """List experiments across target or discovered Flagsmith environments."""
        warnings: list[str] = []
        if not self.settings.has_flagsmith_token:
            raise FlagsmithConnectorError(
                "unconfigured",
                "FLAGSMITH_API_TOKEN is not configured.",
            )

        target_envs: list[dict[str, Any]]
        if environment_key:
            target_envs = [{"api_key": environment_key, "name": environment_key}]
        else:
            target_envs = await self.discover_environments()
            if not target_envs:
                warnings.append(
                    "No Flagsmith environments discovered. Set FLAGSMITH_ENVIRONMENT_API_KEY or FLAGSMITH_PROJECT_ID."
                )
                return [], warnings

        summaries: list[ExperimentSummary] = []
        async with self._client() as client:
            for env in target_envs:
                env_api_key = str(env.get("api_key") or "")
                env_name = str(env.get("name") or env_api_key)
                if not env_api_key:
                    continue
                status_code, payload = await self._request(
                    client,
                    "GET",
                    f"/environments/{env_api_key}/experiments/",
                    allow_not_found=True,
                )
                if status_code == 404 or payload is None:
                    warnings.append(
                        f"Experiments endpoint unavailable for environment '{env_name}' (HTTP {status_code})."
                    )
                    continue
                for item in self._extract_results_list(payload):
                    summaries.append(self._normalize_experiment_summary(item, env_api_key, env_name))

        return summaries, warnings

    @staticmethod
    def _extract_project_id(raw_project: Any) -> str:
        if isinstance(raw_project, dict):
            val = raw_project.get("id")
            return str(val) if val is not None else ""
        return str(raw_project) if raw_project is not None else ""

    @staticmethod
    def _select_default_feature_state(
        states: list[dict[str, Any]],
        feature_id: str,
    ) -> tuple[dict[str, Any] | None, bool | None, Any]:
        """Match a feature's default environment state while preserving falsy values."""
        matching_state = None
        fallback_state = None
        for state in states:
            state_feature = state.get("feature")
            if isinstance(state_feature, dict):
                state_feature_id = (
                    state_feature.get("id")
                    if state_feature.get("id") is not None
                    else state_feature.get("uuid")
                )
            else:
                state_feature_id = (
                    state_feature if state_feature is not None else state.get("feature_id")
                )

            if str(state_feature_id if state_feature_id is not None else "") == feature_id:
                if state.get("feature_segment") is None and state.get("identity") is None:
                    matching_state = state
                    break
                if fallback_state is None:
                    fallback_state = state

        if matching_state is None:
            matching_state = fallback_state

        enabled_value = matching_state.get("enabled") if matching_state is not None else None
        enabled = enabled_value if isinstance(enabled_value, bool) else None

        state_value = None
        if matching_state is not None:
            if "feature_state_value" in matching_state and matching_state["feature_state_value"] is not None:
                state_value = matching_state["feature_state_value"]
            elif "value" in matching_state:
                state_value = matching_state["value"]

        return matching_state, enabled, state_value

    async def list_features(
        self,
        environment_key: str | None = None,
    ) -> tuple[list[FeatureSummary], list[str]]:
        """List project feature definitions and their state in each target environment (read-only)."""
        if not self.settings.has_flagsmith_token:
            raise FlagsmithConnectorError(
                "unconfigured",
                "FLAGSMITH_API_TOKEN is not configured.",
            )

        project_id = self.settings.flagsmith_project_id.strip()
        warnings: list[str] = []
        if environment_key:
            target_envs: list[dict[str, Any]] = [{"api_key": environment_key, "name": environment_key}]
        else:
            target_envs = await self.discover_environments()

        if not target_envs:
            if not project_id:
                raise FlagsmithConnectorError(
                    "unconfigured",
                    "FLAGSMITH_PROJECT_ID is required to list project features.",
                )
            return [], [
                "No Flagsmith environments discovered. Set FLAGSMITH_ENVIRONMENT_API_KEY or FLAGSMITH_PROJECT_ID."
            ]

        features: list[FeatureSummary] = []

        async with self._client() as client:
            if not project_id:
                for env in target_envs:
                    if env.get("project") is not None:
                        project_id = str(env["project"])
                        break
                if not project_id:
                    first_key = str(target_envs[0].get("api_key") or "")
                    if first_key:
                        env_status, env_data = await self._request(
                            client, "GET", f"/environments/{first_key}/", allow_not_found=True
                        )
                        if env_status == 200 and isinstance(env_data, dict) and env_data.get("project") is not None:
                            project_id = str(env_data["project"])
                if not project_id:
                    raise FlagsmithConnectorError(
                        "unconfigured",
                        "FLAGSMITH_PROJECT_ID is required to list project features.",
                    )

            feature_path = f"/projects/{project_id}/features/"
            feature_status, definitions, feature_warnings = await self._fetch_paginated_list(
                client, feature_path, "project features"
            )
            warnings.extend(feature_warnings)
            if feature_status == 404:
                return [], [f"Project feature catalogue unavailable (HTTP {feature_status})."]

            if not definitions:
                return [], warnings

            for env in target_envs:
                env_key = str(env.get("api_key") or "")
                env_name = str(env.get("name") or env_key)
                if not env_key:
                    warnings.append("Skipped an environment without an API key.")
                    continue

                state_path = f"/environments/{env_key}/featurestates/"
                state_status, states, state_warnings = await self._fetch_paginated_list(
                    client, state_path, f"feature states for '{env_name}'"
                )
                warnings.extend(state_warnings)
                if state_status == 404:
                    warnings.append(
                        f"Feature states unavailable for environment '{env_name}' (HTTP {state_status})."
                    )
                    states = []

                for definition in definitions:
                    feature_id = str(definition.get("id") or definition.get("uuid") or "")
                    if not feature_id:
                        continue

                    matching_state, enabled, state_value = self._select_default_feature_state(
                        states, feature_id
                    )

                    features.append(
                        FeatureSummary(
                            id=feature_id,
                            name=str(definition.get("name") or f"Feature {feature_id}"),
                            description=definition.get("description"),
                            type=str(definition.get("type")) if definition.get("type") is not None else None,
                            project_id=project_id,
                            environment_key=env_key,
                            environment_name=env_name,
                            enabled=enabled,
                            value=state_value,
                            feature_state_id=(
                                str(matching_state.get("id"))
                                if matching_state is not None and matching_state.get("id") is not None
                                else None
                            ),
                            source_mode="live",
                        )
                    )

        return features, warnings

    async def get_live_feature_snapshot(
        self,
        feature_id: str,
        environment_key: str,
    ) -> FeatureProposalBaseline:
        """Retrieve a project-scoped, strictly read-only Flagsmith snapshot for one feature & environment."""
        if not self.settings.has_flagsmith_token:
            raise FlagsmithConnectorError(
                "unconfigured",
                "FLAGSMITH_API_TOKEN is not configured.",
                status_code=503,
            )

        clean_feature_id = feature_id.strip()
        clean_env_key = environment_key.strip()
        if not clean_feature_id:
            raise FlagsmithConnectorError("invalid_input", "feature_id is required.", status_code=400)
        if not clean_env_key:
            raise FlagsmithConnectorError(
                "missing_environment", "environment_key is required.", status_code=400
            )

        configured_project_id = self.settings.flagsmith_project_id.strip()
        configured_env_key = self.settings.flagsmith_environment_api_key.strip()
        warnings: list[str] = []

        async with self._client() as client:
            env_status, env_data = await self._request(
                client, "GET", f"/environments/{clean_env_key}/", allow_not_found=True
            )
            if env_status == 404 or not isinstance(env_data, dict):
                raise FlagsmithConnectorError(
                    "not_found",
                    f"Environment '{clean_env_key}' was not found in Flagsmith.",
                    status_code=404,
                )

            env_project_id = self._extract_project_id(env_data.get("project"))

            # Derive authoritative project scope if FLAGSMITH_PROJECT_ID is omitted but an env key is configured
            expected_project_id = configured_project_id
            if not expected_project_id and configured_env_key and clean_env_key != configured_env_key:
                cfg_status, cfg_env_data = await self._request(
                    client, "GET", f"/environments/{configured_env_key}/", allow_not_found=True
                )
                if cfg_status == 200 and isinstance(cfg_env_data, dict):
                    expected_project_id = self._extract_project_id(cfg_env_data.get("project"))

            if expected_project_id:
                if not env_project_id or env_project_id != expected_project_id:
                    raise FlagsmithConnectorError(
                        "permission_denied",
                        "Target environment does not belong to the configured Flagsmith project.",
                        status_code=403,
                    )
                effective_project_id = expected_project_id
            elif env_project_id:
                effective_project_id = env_project_id
            else:
                raise FlagsmithConnectorError(
                    "unconfigured",
                    "FLAGSMITH_PROJECT_ID is required and could not be determined from the environment.",
                    status_code=503,
                )

            feat_status, feat_data = await self._request(
                client,
                "GET",
                f"/projects/{effective_project_id}/features/{clean_feature_id}/",
                allow_not_found=True,
            )
            if feat_status == 404 or not isinstance(feat_data, dict):
                raise FlagsmithConnectorError(
                    "not_found",
                    f"Feature '{clean_feature_id}' was not found in project '{effective_project_id}'.",
                    status_code=404,
                )

            feat_project_id = self._extract_project_id(feat_data.get("project"))
            if feat_project_id and feat_project_id != effective_project_id:
                raise FlagsmithConnectorError(
                    "permission_denied",
                    "Feature definition does not belong to the configured Flagsmith project.",
                    status_code=403,
                )

            state_status, states, state_warnings = await self._fetch_paginated_list(
                client,
                f"/environments/{clean_env_key}/featurestates/?feature={clean_feature_id}",
                f"feature states for '{clean_env_key}'",
            )
            warnings.extend(state_warnings)

            matching_state: dict[str, Any] | None = None
            enabled: bool | None = None
            state_value: Any = None
            if state_status == 404:
                warnings.append(
                    f"Feature states unavailable for environment '{env_data.get('name') or clean_env_key}' (HTTP 404)."
                )
            else:
                matching_state, enabled, state_value = self._select_default_feature_state(
                    states, clean_feature_id
                )
                if matching_state is None:
                    warnings.append(
                        f"No environment feature state found for feature '{clean_feature_id}' in '{env_data.get('name') or clean_env_key}'."
                    )

        mv_options = (
            [opt for opt in feat_data.get("multivariate_options", []) if isinstance(opt, dict)]
            if isinstance(feat_data.get("multivariate_options"), list)
            else []
        )

        return FeatureProposalBaseline(
            feature_id=clean_feature_id,
            feature_name=str(feat_data.get("name") or f"Feature {clean_feature_id}"),
            description=feat_data.get("description"),
            feature_type=str(feat_data.get("type")) if feat_data.get("type") is not None else None,
            project_id=effective_project_id,
            environment_key=str(env_data.get("api_key") or clean_env_key),
            environment_name=str(env_data.get("name") or clean_env_key),
            enabled=enabled,
            value=state_value,
            feature_state_id=(
                str(matching_state.get("id"))
                if matching_state is not None and matching_state.get("id") is not None
                else None
            ),
            multivariate_options=mv_options,
            source_mode="live",
            captured_at=datetime.now(timezone.utc).isoformat(),
            warnings=warnings,
        )

    async def get_experiment_bundle(
        self,
        experiment_id: str,
        environment_key: str | None = None,
    ) -> FlagsmithBundle:
        """Retrieve experiment details, results, exposures, feature config, versions, and audit logs."""
        env_key = (environment_key or self.settings.flagsmith_environment_api_key).strip()
        if not env_key:
            envs = await self.discover_environments()
            if envs:
                env_key = str(envs[0].get("api_key") or "")
        if not env_key:
            raise FlagsmithConnectorError(
                "missing_environment",
                "Environment API key is required to retrieve Flagsmith experiment details.",
            )

        endpoints_queried: list[str] = []
        retrieved_sources: list[str] = []
        unavailable_sources: list[str] = []

        async with self._client() as client:
            exp_path = f"/environments/{env_key}/experiments/{experiment_id}/"
            endpoints_queried.append(exp_path)
            status_code, raw_exp = await self._request(client, "GET", exp_path, allow_not_found=True)
            if status_code == 404 or not isinstance(raw_exp, dict):
                raise FlagsmithConnectorError(
                    "not_found",
                    f"Experiment '{experiment_id}' was not found in environment '{env_key}'.",
                    status_code=404,
                )
            retrieved_sources.append(f"experiment_metadata ({exp_path})")

            # Results
            results_path = f"/environments/{env_key}/experiments/{experiment_id}/results/"
            endpoints_queried.append(results_path)
            raw_results = await self._optional_get(
                client, results_path, "experiment_results", retrieved_sources, unavailable_sources
            )

            # Exposures
            exposures_path = f"/environments/{env_key}/experiments/{experiment_id}/exposures/"
            endpoints_queried.append(exposures_path)
            raw_exposures = await self._optional_get(
                client, exposures_path, "experiment_exposures", retrieved_sources, unavailable_sources
            )

            # Environment metadata (for environment id and v2 versioning flag)
            env_path = f"/environments/{env_key}/"
            endpoints_queried.append(env_path)
            raw_env = await self._optional_get(
                client, env_path, "environment_metadata", retrieved_sources, unavailable_sources
            )

            feature_info = raw_exp.get("feature") if isinstance(raw_exp.get("feature"), dict) else {}
            feature_id = str(
                feature_info.get("id") or raw_exp.get("feature_id") or raw_exp.get("feature") or ""
            )
            project_id = str(
                (raw_env or {}).get("project")
                or self.settings.flagsmith_project_id
                or raw_exp.get("project_id")
                or ""
            )
            env_id = str((raw_env or {}).get("id") or self.settings.flagsmith_environment_id or "")

            raw_feature: dict[str, Any] | None = None
            raw_feature_states: list[dict[str, Any]] = []
            raw_versions: list[dict[str, Any]] = []
            raw_audit_logs: list[dict[str, Any]] = []

            if feature_id and project_id:
                feat_path = f"/projects/{project_id}/features/{feature_id}/"
                endpoints_queried.append(feat_path)
                feat_data = await self._optional_get(
                    client, feat_path, "feature_definition", retrieved_sources, unavailable_sources
                )
                if isinstance(feat_data, dict):
                    raw_feature = feat_data

            if feature_id:
                fs_path = f"/environments/{env_key}/featurestates/"
                endpoints_queried.append(f"{fs_path}?feature={feature_id}")
                fs_data = await self._optional_get(
                    client,
                    fs_path,
                    "feature_states",
                    retrieved_sources,
                    unavailable_sources,
                    params={"feature": feature_id},
                )
                raw_feature_states = self._extract_results_list(fs_data)

            if env_id and feature_id:
                ver_path = f"/environments/{env_id}/features/{feature_id}/versions/"
                endpoints_queried.append(ver_path)
                ver_data = await self._optional_get(
                    client, ver_path, "feature_versions", retrieved_sources, unavailable_sources
                )
                raw_versions = self._extract_results_list(ver_data)
            else:
                unavailable_sources.append("feature_versions (missing environment_id or feature_id)")

            audit_params = {"project": project_id} if project_id else None
            audit_path = "/audit/"
            endpoints_queried.append(audit_path)
            audit_data = await self._optional_get(
                client,
                audit_path,
                "audit_logs",
                retrieved_sources,
                unavailable_sources,
                params=audit_params,
            )
            raw_audit_logs = self._extract_results_list(audit_data)

        detail = self._build_experiment_detail(
            raw_exp=raw_exp,
            env_key=env_key,
            env_name=str((raw_env or {}).get("name") or env_key),
            raw_results=raw_results,
            raw_exposures=raw_exposures,
            raw_feature=raw_feature,
            raw_feature_states=raw_feature_states,
            raw_versions=raw_versions,
            raw_audit_logs=raw_audit_logs,
            retrieved_sources=retrieved_sources,
            unavailable_sources=unavailable_sources,
        )

        return FlagsmithBundle(
            experiment_detail=detail,
            raw_experiment=raw_exp,
            raw_results=raw_results,
            raw_exposures=raw_exposures,
            raw_feature=raw_feature,
            raw_feature_states=raw_feature_states,
            raw_versions=raw_versions,
            raw_audit_logs=raw_audit_logs,
            endpoints_queried=endpoints_queried,
            retrieved_sources=retrieved_sources,
            unavailable_sources=unavailable_sources,
        )

    async def execute_experiment_lifecycle_action(
        self,
        environment_key: str,
        experiment_id: str,
        action: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Execute a verified Flagsmith experiment lifecycle action and re-read state to verify."""
        if action not in {"pause_experiment", "complete_experiment"}:
            raise FlagsmithConnectorError(
                "unsupported_action",
                f"Action '{action}' is not a supported Flagsmith write operation.",
            )
        endpoint_suffix = "pause" if action == "pause_experiment" else "complete"
        async with self._client() as client:
            _, action_resp = await self._request(
                client,
                "POST",
                f"/environments/{environment_key}/experiments/{experiment_id}/{endpoint_suffix}/",
            )
            _, verified_exp = await self._request(
                client,
                "GET",
                f"/environments/{environment_key}/experiments/{experiment_id}/",
            )
        return (
            action_resp if isinstance(action_resp, dict) else {"response": action_resp},
            verified_exp if isinstance(verified_exp, dict) else {"response": verified_exp},
        )

    async def _optional_get(
        self,
        client: httpx.AsyncClient,
        path: str,
        label: str,
        retrieved_sources: list[str],
        unavailable_sources: list[str],
        params: dict[str, Any] | None = None,
    ) -> Any:
        try:
            status_code, data = await self._request(client, "GET", path, params=params, allow_not_found=True)
            if status_code == 404 or data is None:
                unavailable_sources.append(f"{label} (unavailable or not computed)")
                return None
            retrieved_sources.append(f"{label} ({path})")
            return data
        except FlagsmithConnectorError as exc:
            unavailable_sources.append(f"{label} ({exc.code}: {exc.message})")
            return None

    @staticmethod
    def _normalize_experiment_summary(
        raw: dict[str, Any],
        env_key: str,
        env_name: str,
    ) -> ExperimentSummary:
        feature = raw.get("feature") if isinstance(raw.get("feature"), dict) else {}
        metrics = raw.get("metrics") if isinstance(raw.get("metrics"), list) else []
        variants = raw.get("variants") if isinstance(raw.get("variants"), list) else []
        if not variants and str(feature.get("type") or "").upper() == "MULTIVARIATE":
            options = feature.get("multivariate_options")
            if isinstance(options, list):
                control_present = feature.get("initial_value") is not None
                variants = ([{"is_control": True}] if control_present else []) + [
                    option for option in options if isinstance(option, dict)
                ]
        missing: list[str] = []
        if not metrics:
            missing.append("No metrics attached in experiment summary")
        return ExperimentSummary(
            id=str(raw.get("id") or raw.get("uuid") or ""),
            name=str(raw.get("name") or feature.get("name") or f"Experiment {raw.get('id')}"),
            feature_name=feature.get("name") or raw.get("feature_name"),
            feature_id=str(feature.get("id") or raw.get("feature_id") or raw.get("feature") or "") or None,
            environment_key=env_key,
            environment_name=env_name,
            status=str(raw.get("status") or "unknown"),
            source_mode="live",
            started_at=raw.get("started_at") or raw.get("created_at"),
            updated_at=raw.get("updated_at"),
            variant_count=len(variants),
            metric_count=len(metrics),
            total_exposures=raw.get("total_exposures"),
            has_results=bool(raw.get("has_results", False)),
            has_exposures=bool(raw.get("has_exposures", False)),
            missing_data_reasons=missing,
        )

    def _build_experiment_detail(
        self,
        raw_exp: dict[str, Any],
        env_key: str,
        env_name: str,
        raw_results: Any,
        raw_exposures: Any,
        raw_feature: dict[str, Any] | None,
        raw_feature_states: list[dict[str, Any]],
        raw_versions: list[dict[str, Any]],
        raw_audit_logs: list[dict[str, Any]],
        retrieved_sources: list[str],
        unavailable_sources: list[str],
    ) -> ExperimentDetail:
        feature = raw_exp.get("feature") if isinstance(raw_exp.get("feature"), dict) else {}
        feature_data = raw_feature if isinstance(raw_feature, dict) and raw_feature else feature
        feature_name = feature.get("name") or feature_data.get("name") or raw_exp.get("feature_name")
        feature_id = str(feature.get("id") or feature_data.get("id") or raw_exp.get("feature_id") or "")

        # Feature-state allocations describe feature configuration, not necessarily
        # the experiment's configured variant split. Only experiment variant records
        # may supply expected_weight_pct.
        mv_options = feature_data.get("multivariate_options")
        if not isinstance(mv_options, list):
            mv_options = []
        mv_options = [option for option in mv_options if isinstance(option, dict)]
        is_multivariate = str(feature_data.get("type") or feature.get("type") or "").upper() == "MULTIVARIATE"

        # Parse exposures map
        exposure_by_variant: dict[str, int] = {}
        if isinstance(raw_exposures, dict):
            for item in raw_exposures.get("variants") or raw_exposures.get("exposures") or []:
                if isinstance(item, dict):
                    vid = str(item.get("variant_id") or item.get("variant") or item.get("name") or "")
                    cnt = item.get("exposures") if item.get("exposures") is not None else item.get("count")
                    if vid and cnt is not None:
                        exposure_by_variant[vid] = int(cnt)
        elif isinstance(raw_exposures, list):
            for item in raw_exposures:
                if isinstance(item, dict):
                    vid = str(item.get("variant_id") or item.get("variant") or item.get("name") or "")
                    cnt = item.get("exposures") if item.get("exposures") is not None else item.get("count")
                    if vid and cnt is not None:
                        exposure_by_variant[vid] = int(cnt)

        # Parse results map
        conversions_by_variant: dict[str, int] = {}
        win_prob_by_variant: dict[str, float] = {}
        if isinstance(raw_results, dict):
            for item in raw_results.get("variants") or raw_results.get("results") or []:
                if isinstance(item, dict):
                    vid = str(item.get("variant_id") or item.get("variant") or item.get("name") or "")
                    conv = item.get("conversions")
                    if vid and conv is not None:
                        conversions_by_variant[vid] = int(conv)
                    wp = item.get("chance_to_win") or item.get("win_probability")
                    if vid and wp is not None:
                        win_prob_by_variant[vid] = float(wp)

        raw_variants = raw_exp.get("variants") if isinstance(raw_exp.get("variants"), list) else []
        if not raw_variants and is_multivariate and mv_options:
            raw_variants = []
            initial_value = feature_data.get("initial_value")
            if initial_value is not None:
                raw_variants.append({
                    "id": "control",
                    "name": "Control",
                    "string_value": initial_value,
                    "is_control": True,
                })
            for option in mv_options:
                option_row = dict(option)
                option_row["name"] = (
                    option.get("key")
                    or option.get("name")
                    or option.get("string_value")
                    or str(option.get("id") or "Variant")
                )
                option_row["is_control"] = False
                raw_variants.append(option_row)

        variants: list[VariantSummary] = []
        total_exposures = sum(exposure_by_variant.values()) if exposure_by_variant else None
        for idx, rv in enumerate(raw_variants):
            if not isinstance(rv, dict):
                continue
            vid = str(rv.get("id") or rv.get("variant_id") or rv.get("name") or f"variant-{idx}")
            name = str(rv.get("name") or rv.get("string_value") or vid)
            exp_cnt = exposure_by_variant.get(vid, exposure_by_variant.get(name, rv.get("exposures")))
            conv_cnt = conversions_by_variant.get(vid, conversions_by_variant.get(name, rv.get("conversions")))
            # Preserve explicit zero; do not infer an experiment split from feature states.
            weight = rv.get("percentage_allocation")
            share = (
                round((exp_cnt / total_exposures) * 100.0, 2)
                if exp_cnt is not None and total_exposures and total_exposures > 0
                else None
            )
            conv_rate = (
                round(conv_cnt / exp_cnt, 6)
                if conv_cnt is not None and exp_cnt is not None and exp_cnt > 0
                else None
            )
            variants.append(
                VariantSummary(
                    variant_id=vid,
                    name=name,
                    expected_weight_pct=float(weight) if weight is not None else None,
                    actual_exposures=int(exp_cnt) if exp_cnt is not None else None,
                    actual_share_pct=share,
                    conversions=int(conv_cnt) if conv_cnt is not None else None,
                    conversion_rate=conv_rate,
                    flagsmith_win_probability=win_prob_by_variant.get(vid, win_prob_by_variant.get(name)),
                    is_control=bool(rv.get("is_control", idx == 0)),
                )
            )

        raw_metrics = raw_exp.get("metrics") if isinstance(raw_exp.get("metrics"), list) else []
        metrics: list[MetricSummary] = []
        for idx, rm in enumerate(raw_metrics):
            if isinstance(rm, dict):
                total_ev = rm.get("total_events")
                metrics.append(
                    MetricSummary(
                        metric_id=str(rm.get("id") or f"metric-{idx}"),
                        name=str(rm.get("metric_name") or rm.get("name") or f"Metric {idx + 1}"),
                        event_name=rm.get("event_name"),
                        metric_type=rm.get("metric_type") or rm.get("type"),
                        total_events=int(total_ev) if total_ev is not None else None,
                        has_data=bool(total_ev and int(total_ev) > 0),
                        last_event_at=rm.get("last_event_at"),
                    )
                )

        missing_reasons = list(unavailable_sources)
        if not metrics:
            missing_reasons.append("No metrics defined or returned for this experiment.")
        if raw_exposures is None:
            missing_reasons.append("Experiment exposure counts are not yet available.")
        if raw_results is None:
            missing_reasons.append("Experiment statistical results are not yet computed.")

        return ExperimentDetail(
            id=str(raw_exp.get("id") or ""),
            name=str(raw_exp.get("name") or feature_name or f"Experiment {raw_exp.get('id')}"),
            feature_name=feature_name,
            feature_id=feature_id or None,
            environment_key=env_key,
            environment_name=env_name,
            status=str(raw_exp.get("status") or "unknown"),
            source_mode="live",
            started_at=raw_exp.get("started_at") or raw_exp.get("created_at"),
            updated_at=raw_exp.get("updated_at"),
            variant_count=len(variants),
            metric_count=len(metrics),
            total_exposures=total_exposures,
            has_results=raw_results is not None,
            has_exposures=raw_exposures is not None,
            missing_data_reasons=missing_reasons,
            description=raw_exp.get("description"),
            variants=variants,
            metrics=metrics,
            feature_config={
                "feature": raw_feature or {},
                "feature_states": raw_feature_states,
            },
            feature_versions=raw_versions,
            audit_events=raw_audit_logs,
            raw_metadata={"experiment": raw_exp, "results": raw_results, "exposures": raw_exposures},
            retrieved_sources=retrieved_sources,
            unavailable_sources=unavailable_sources,
        )

