"""Cryptographic content binding and policy re-validation for human approval workflows.

Guarantees:
- Every approval request is bound to the SHA-256 hash of its canonical proposed payload.
- Supplying a mismatched expected_content_sha256 rejects approval with 409 Conflict.
- Any human-edited reply is re-checked against organization restricted commitments and
  prompt-injection / directive-override markers before external dispatch.
"""

import hashlib
import json
from typing import Any

from app.core.errors import ConflictError, ValidationDomainError
from app.infrastructure.ai.sanitizer import sanitize_untrusted_text


def compute_payload_sha256(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_approval_content_hash(stored_hash: str | None, expected_hash: str | None) -> None:
    if expected_hash is None:
        return
    if not stored_hash or stored_hash != expected_hash.strip().lower():
        raise ConflictError(
            "Approval payload content hash mismatch; the proposed content changed since it was loaded."
        )


def validate_edited_reply_against_policy(
    edited_reply: str,
    *,
    restricted_commitments: list[str] | None = None,
) -> str:
    cleaned = edited_reply.strip()
    if not cleaned:
        raise ValidationDomainError("Edited reply cannot be empty.")

    scan = sanitize_untrusted_text(cleaned)
    if scan.injection_detected:
        raise ValidationDomainError(
            f"Edited reply contains disallowed directive patterns ({', '.join(scan.matched_rules)})."
        )

    lower = cleaned.lower()
    for phrase in restricted_commitments or []:
        p = phrase.strip().lower()
        if p and p in lower:
            raise ValidationDomainError(
                f"Edited reply violates organization restricted commitment policy: '{phrase}'."
            )

    return cleaned
