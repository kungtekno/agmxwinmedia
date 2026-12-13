#!/usr/bin/env python3
"""Non-bypassable CLI hook: Owner Approval Gate for irreversible actions."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.governance.hooks import issue_owner_approval, verify_owner_approval  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="MXWIN Media Owner Approval Gate")
    parser.add_argument("--mode", choices=["issue", "verify"], default="verify")
    parser.add_argument("--action", required=True)
    parser.add_argument("--payload-json", required=True, help="JSON string or @path to JSON payload")
    parser.add_argument("--token", required=True, help="Path to approval token JSON")
    parser.add_argument("--ttl-hours", type=int, default=24)
    parser.add_argument("--note", default="")
    parser.add_argument("--secret", default=os.getenv("MXWIN_OWNER_APPROVAL_SECRET", ""))
    args = parser.parse_args()

    if not args.secret:
        print(json.dumps({"hook": "approval_gate", "allowed": False, "message": "BLOCKED: missing MXWIN_OWNER_APPROVAL_SECRET"}))
        return 2

    if args.payload_json.startswith("@"):
        payload = json.loads(Path(args.payload_json[1:]).read_text(encoding="utf-8"))
    else:
        payload = json.loads(args.payload_json)

    if args.mode == "issue":
        tok = issue_owner_approval(
            action_type=args.action,
            payload=payload,
            secret=args.secret,
            ttl_hours=args.ttl_hours,
            note=args.note,
            output_path=args.token,
        )
        print(json.dumps({"hook": "approval_gate", "allowed": True, "expires_at": tok.expires_at.isoformat()}))
        return 0

    ok, msg = verify_owner_approval(
        token_path=args.token,
        expected_action_type=args.action,
        payload=payload,
        secret=args.secret,
    )
    print(json.dumps({"hook": "approval_gate", "allowed": ok, "message": msg}))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
