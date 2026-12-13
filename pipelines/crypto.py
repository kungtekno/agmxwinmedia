"""Shared cryptographic hashing and HMAC signing helpers for MXWIN Media governance."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Any


def sha256_file(path: str | Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_canonical_json(payload: Any) -> str:
    """Compute deterministic SHA-256 hex digest of a JSON-serializable payload."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def compute_hmac_sha256(secret: str, message: str) -> str:
    """Compute HMAC-SHA256 hex digest."""
    if not secret:
        raise ValueError("Signing secret must be non-empty.")
    return hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_hmac_sha256(secret: str, message: str, signature_hex: str) -> bool:
    """Constant-time verification of HMAC-SHA256 signature."""
    if not secret or not signature_hex:
        return False
    expected = compute_hmac_sha256(secret, message)
    return hmac.compare_digest(expected, signature_hex)
