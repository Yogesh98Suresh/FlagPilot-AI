"""Stable fingerprint shared by proposal writes and the data migration."""

import hashlib
import json
from typing import Any


def proposal_dedupe_key(
    *,
    organization_id: str,
    project_id: str,
    feature_id: str,
    environment_key: str,
    change_enabled: bool,
    proposed_enabled: bool | None,
    change_value: bool,
    proposed_value: Any,
) -> str:
    canonical = json.dumps(
        [
            organization_id,
            project_id,
            feature_id,
            environment_key,
            change_enabled,
            proposed_enabled,
            change_value,
            proposed_value,
        ],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
