#!/usr/bin/env python3
"""Non-bypassable CLI hook: QC Cryptographic Signature Guard."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.governance.hooks import sign_qc_pass, verify_qc_signature  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="MXWIN Media QC Signature Guard")
    parser.add_argument("--mode", choices=["sign", "verify"], default="verify")
    parser.add_argument("--qc-report", required=True)
    parser.add_argument("--sig", required=True)
    parser.add_argument("--master-9x16", default=None)
    parser.add_argument("--master-16x9", default=None)
    parser.add_argument("--secret", default=os.getenv("MXWIN_QC_SIGNING_SECRET", ""))
    args = parser.parse_args()

    if not args.secret:
        print(json.dumps({"hook": "qc_signature_guard", "allowed": False, "message": "BLOCKED: missing MXWIN_QC_SIGNING_SECRET"}))
        return 2

    if args.mode == "sign":
        try:
            sig = sign_qc_pass(
                qc_report_path=args.qc_report,
                secret=args.secret,
                output_sig_path=args.sig,
                master_9x16_path=args.master_9x16,
                master_16x9_path=args.master_16x9,
            )
            print(json.dumps({"hook": "qc_signature_guard", "allowed": True, "signed_episode": sig.episode_id}))
            return 0
        except Exception as exc:
            print(json.dumps({"hook": "qc_signature_guard", "allowed": False, "message": str(exc)}))
            return 2

    ok, msg = verify_qc_signature(
        sig_path=args.sig,
        qc_report_path=args.qc_report,
        secret=args.secret,
        master_9x16_path=args.master_9x16,
        master_16x9_path=args.master_16x9,
    )
    print(json.dumps({"hook": "qc_signature_guard", "allowed": ok, "message": msg}))
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
