#!/usr/bin/env python3
"""Non-bypassable CLI hook: Anti-Mutation Guard protecting AGENTS.md, hooks, and brand packs."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.governance.hooks import check_mutation_allowed  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="MXWIN Media Anti-Mutation Guard")
    parser.add_argument("--path", action="append", required=True, help="Relative repo path(s) being modified")
    parser.add_argument("--token", default=None, help="Owner approval token path if modifying protected files")
    parser.add_argument("--secret", default=os.getenv("MXWIN_OWNER_APPROVAL_SECRET", ""))
    args = parser.parse_args()

    ok, msg = check_mutation_allowed(
        relative_target_paths=args.path,
        approval_token_path=args.token,
        secret=args.secret,
    )
    print(json.dumps({"hook": "anti_mutation_guard", "allowed": ok, "message": msg}))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
