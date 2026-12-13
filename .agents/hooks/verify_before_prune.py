#!/usr/bin/env python3
"""Non-bypassable CLI hook: Verify-Before-Prune Guard for Google Drive archival."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.governance.hooks import verify_and_prune  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="MXWIN Media Verify-Before-Prune Guard")
    parser.add_argument("--file", required=True, help="Local/cloud scratch file to prune")
    parser.add_argument("--receipt", required=True, help="Path to drive_archive_receipt.json")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    ok, msg = verify_and_prune(
        local_file_path=args.file,
        receipt_path=args.receipt,
        dry_run=args.dry_run,
    )
    print(json.dumps({"hook": "verify_before_prune", "allowed": ok, "message": msg}))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
