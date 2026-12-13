#!/usr/bin/env python3
"""Non-bypassable CLI hook: Provenance & Clean-Room IP Guard."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.governance.hooks import check_provenance_and_ip  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="MXWIN Media Provenance & Clean-Room IP Guard")
    parser.add_argument("--provenance", required=True, help="Path to provenance.json")
    parser.add_argument("--policy", required=True, help="Path to eeat_policy.json")
    parser.add_argument("--text", action="append", default=[], help="Optional script/brief paths to scan")
    parser.add_argument("--skip-cliche-check", action="store_true")
    args = parser.parse_args()

    ok, violations = check_provenance_and_ip(
        provenance_path=args.provenance,
        eeat_policy_path=args.policy,
        text_artifact_paths=args.text,
        enforce_cliche_check=not args.skip_cliche_check,
    )
    print(json.dumps({"hook": "provenance_ip_guard", "allowed": ok, "violations": violations}))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
