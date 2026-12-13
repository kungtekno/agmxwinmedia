#!/usr/bin/env python3
"""Production treg.to Streamable-HTTP MCP client integrated with MXWIN budget_guard & cost_ledger."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from engine.governance.hooks import check_budget  # noqa: E402
from engine.schemas.governance import CostLedgerEntry  # noqa: E402

TREG_MCP_URL = "https://treg.to/mcp"


class TregAPIError(RuntimeError):
    """Raised on treg.to MCP transport or tool errors."""


class TregClient:
    """Budget-guarded Streamable HTTP MCP client for https://treg.to/mcp."""

    def __init__(
        self,
        token: str | None = None,
        mcp_url: str = TREG_MCP_URL,
        timeout_sec: int = 45,
    ) -> None:
        self.token = (
            token
            if token is not None
            else (os.getenv("TREG_API_KEY") or os.getenv("TREG_TOKEN", ""))
        )
        self.mcp_url = mcp_url
        self.timeout_sec = timeout_sec
        self._req_counter = 0

    def _rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.token:
            raise TregAPIError("Neither TREG_API_KEY nor TREG_TOKEN is set.")
        self._req_counter += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._req_counter,
            "method": method,
            "params": params or {},
        }
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "MXWIN-Media-Agent/0.1",
        }
        req = urllib.request.Request(
            self.mcp_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                raw = resp.read().decode("utf-8")
                parsed = json.loads(raw)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise TregAPIError(f"HTTP {exc.code} on MCP {method}: {body[:400]}") from exc
        except urllib.error.URLError as exc:
            raise TregAPIError(f"Network error on MCP {method}: {exc.reason}") from exc

        if "error" in parsed:
            raise TregAPIError(f"MCP error on {method}: {parsed['error']}")
        return parsed.get("result", {})

    def _tool_call(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        res = self._rpc("tools/call", {"name": name, "arguments": arguments or {}})
        if res.get("isError"):
            raise TregAPIError(f"treg tool '{name}' failed: {res.get('content')}")
        if isinstance(res.get("structuredContent"), dict):
            return res["structuredContent"]
        content = res.get("content", [])
        if content and isinstance(content[0], dict) and "text" in content[0]:
            text = content[0]["text"]
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return {"text": text}
        return res

    # --- Free account, balance, tools & catalog discovery ---
    def balance(self) -> dict[str, Any]:
        return self._tool_call("balance")

    def my_tools(self) -> dict[str, Any]:
        return self._tool_call("my_tools")

    def resources_list(self, provider: str = "") -> dict[str, Any]:
        args = {"provider": provider} if provider else {}
        return self._tool_call("resources_list", args)

    def catalog_search(self, query: str, limit: int = 8) -> dict[str, Any]:
        return self._tool_call("catalog_search", {"query": query, "limit": limit})

    def catalog_get(self, endpoint_id: str) -> dict[str, Any]:
        return self._tool_call("catalog_get", {"endpoint_id": endpoint_id})

    # --- Metered / own-account tool execution with mandatory budget_guard + cost_ledger ---
    def call(
        self,
        endpoint_id: str,
        method: str = "GET",
        query: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        estimated_cost_usd: float = 0.01,
        max_cost_usd: float | None = None,
        cost_ledger_path: Path | None = None,
        brand_id: str = "phase0_research",
        episode_id: str = "phase0_audit",
        stage: str = "T0_RESEARCH",
        max_episode_usd: float | None = None,
        max_monthly_usd: float | None = None,
    ) -> dict[str, Any]:
        ledger = cost_ledger_path or (REPO_ROOT / "ledger" / "cost_ledger.jsonl")
        ep_cap = (
            max_episode_usd
            if max_episode_usd is not None
            else float(os.getenv("MXWIN_MAX_EPISODE_USD", "5.0"))
        )
        mo_cap = (
            max_monthly_usd
            if max_monthly_usd is not None
            else float(os.getenv("MXWIN_MAX_MONTHLY_USD", "150.0"))
        )

        ok, msg = check_budget(
            cost_ledger_path=ledger,
            episode_id=episode_id,
            proposed_cost_usd=estimated_cost_usd,
            max_episode_usd=ep_cap,
            max_monthly_usd=mo_cap,
        )
        if not ok:
            raise TregAPIError(f"Budget guard blocked treg call '{endpoint_id}': {msg}")

        args: dict[str, Any] = {"endpoint_id": endpoint_id, "method": method.upper()}
        if query:
            args["query"] = query
        if params:
            args["params"] = params
        if body is not None:
            args["body"] = body
        if max_cost_usd is not None:
            args["max_cost_usd"] = max_cost_usd

        result = self._tool_call("call", args)

        actual_cost = float(result.get("cost_usd", result.get("charged_usd", estimated_cost_usd)) or 0.0)
        ledger.parent.mkdir(parents=True, exist_ok=True)
        entry = CostLedgerEntry(
            ts=datetime.now(timezone.utc),
            brand_id=brand_id,
            episode_id=episode_id,
            stage=stage,
            provider=f"treg:{endpoint_id}",
            unit="call",
            quantity=1.0,
            cost_usd=actual_cost,
            worker=os.getenv("MXWIN_WORKER_ID", "cloud_agent"),
        )
        with ledger.open("a", encoding="utf-8") as fh:
            fh.write(entry.model_dump_json() + "\n")

        return result


def run_smoke_test() -> int:
    client = TregClient()
    bal = client.balance()
    mt = client.my_tools()
    cat = client.catalog_search("youtube trending videos", limit=3)

    summary = {
        "status": "CONNECTED",
        "team": bal.get("team_name") or bal.get("team"),
        "balance_usd": bal.get("balance_usd"),
        "connected_own_tools": [t.get("name") for t in mt.get("tools", []) if isinstance(t, dict)],
        "sample_catalog_hits": len(cat.get("results", cat.get("endpoints", [])))
        if isinstance(cat, dict)
        else 0,
    }
    print(json.dumps(summary, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="MXWIN treg.to MCP client")
    parser.add_argument("--smoke", action="store_true", help="Run zero-cost live MCP smoke test")
    args = parser.parse_args()
    if args.smoke:
        return run_smoke_test()
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
