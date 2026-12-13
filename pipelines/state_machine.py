"""SQLite-backed episode DAG state machine with bounded retries, circuit breaker, and cost ledger."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Final

from engine.schemas.governance import CostLedgerEntry

MAX_RETRIES_PER_STAGE: Final[int] = 2

VALID_TRANSITIONS: Final[dict[str, set[str]]] = {
    "T1_RESEARCH_INTENT": {"T2_PITCH_KILL_GATE", "ESCALATED_OWNER", "KILLED"},
    "T2_PITCH_KILL_GATE": {"T2_SCRIPT_LOCK", "T1_RESEARCH_INTENT", "ESCALATED_OWNER", "KILLED"},
    "T2_SCRIPT_LOCK": {"T3_STORYBOARD_ANIMATIC", "ESCALATED_OWNER", "KILLED"},
    "T3_STORYBOARD_ANIMATIC": {"T3_ANIMATIC_CHECK", "ESCALATED_OWNER", "KILLED"},
    "T3_ANIMATIC_CHECK": {
        "T4_FULL_RENDER",
        "T3_STORYBOARD_ANIMATIC",
        "ESCALATED_OWNER",
        "KILLED",
    },
    "T4_FULL_RENDER": {"T5_DUAL_QC", "ESCALATED_OWNER", "KILLED"},
    "T5_DUAL_QC": {"T6_PUBLISH_ARCHIVE", "T4_FULL_RENDER", "ESCALATED_OWNER", "KILLED"},
    "T6_PUBLISH_ARCHIVE": {"T7_ANALYTICS_LOOP", "ESCALATED_OWNER"},
    "T7_ANALYTICS_LOOP": {"COMPLETED"},
    "ESCALATED_OWNER": {"T1_RESEARCH_INTENT", "T3_STORYBOARD_ANIMATIC", "T4_FULL_RENDER", "KILLED"},
    "COMPLETED": set(),
    "KILLED": set(),
}


class StateTransitionError(RuntimeError):
    """Raised when an invalid DAG transition or locked escalated state is requested."""


@dataclass(frozen=True)
class EpisodeRecord:
    episode_id: str
    brand_id: str
    stage: str
    retry_count: int
    escalation_reason: str | None
    updated_at: str


class PipelineStateMachine:
    """Resumable SQLite state machine enforcing bounded retries and escalation circuit breaker."""

    def __init__(self, db_path: str | Path, cost_ledger_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.cost_ledger_path = Path(cost_ledger_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.cost_ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS episodes (
                    episode_id TEXT PRIMARY KEY,
                    brand_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    escalation_reason TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS stage_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_id TEXT NOT NULL,
                    from_stage TEXT,
                    to_stage TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    def create_episode(self, episode_id: str, brand_id: str) -> EpisodeRecord:
        now = self._now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO episodes (episode_id, brand_id, stage, retry_count, escalation_reason, updated_at)
                VALUES (?, ?, 'T1_RESEARCH_INTENT', 0, NULL, ?)
                """,
                (episode_id, brand_id, now),
            )
            conn.execute(
                """
                INSERT INTO stage_events (episode_id, from_stage, to_stage, note, created_at)
                VALUES (?, NULL, 'T1_RESEARCH_INTENT', 'episode_created', ?)
                """,
                (episode_id, now),
            )
        return self.get_episode(episode_id)

    def get_episode(self, episode_id: str) -> EpisodeRecord:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM episodes WHERE episode_id = ?", (episode_id,)
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown episode_id: {episode_id}")
        return EpisodeRecord(
            episode_id=row["episode_id"],
            brand_id=row["brand_id"],
            stage=row["stage"],
            retry_count=row["retry_count"],
            escalation_reason=row["escalation_reason"],
            updated_at=row["updated_at"],
        )

    def transition(self, episode_id: str, to_stage: str, note: str = "") -> EpisodeRecord:
        rec = self.get_episode(episode_id)
        if rec.stage == "ESCALATED_OWNER":
            raise StateTransitionError(
                f"Episode '{episode_id}' is ESCALATED_OWNER ({rec.escalation_reason}). "
                "Requires explicit owner resolution before resuming."
            )
        allowed = VALID_TRANSITIONS.get(rec.stage, set())
        if to_stage not in allowed:
            raise StateTransitionError(
                f"Illegal transition for '{episode_id}': {rec.stage} -> {to_stage}. "
                f"Allowed: {sorted(allowed)}"
            )
        now = self._now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE episodes
                SET stage = ?, retry_count = 0, updated_at = ?
                WHERE episode_id = ?
                """,
                (to_stage, now, episode_id),
            )
            conn.execute(
                """
                INSERT INTO stage_events (episode_id, from_stage, to_stage, note, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (episode_id, rec.stage, to_stage, note, now),
            )
        return self.get_episode(episode_id)

    def record_failure_and_retry(
        self, episode_id: str, reason: str, retry_target_stage: str | None = None
    ) -> EpisodeRecord:
        """Increment retry count; auto-escalate to ESCALATED_OWNER on failure > MAX_RETRIES_PER_STAGE."""
        rec = self.get_episode(episode_id)
        if rec.stage == "ESCALATED_OWNER":
            raise StateTransitionError(f"Episode '{episode_id}' is already ESCALATED_OWNER.")

        next_retry = rec.retry_count + 1
        now = self._now_iso()

        if next_retry > MAX_RETRIES_PER_STAGE:
            escalation_msg = (
                f"Circuit breaker tripped at {rec.stage} after {MAX_RETRIES_PER_STAGE} retries: {reason}"
            )
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE episodes
                    SET stage = 'ESCALATED_OWNER', retry_count = ?, escalation_reason = ?, updated_at = ?
                    WHERE episode_id = ?
                    """,
                    (next_retry, escalation_msg, now, episode_id),
                )
                conn.execute(
                    """
                    INSERT INTO stage_events (episode_id, from_stage, to_stage, note, created_at)
                    VALUES (?, ?, 'ESCALATED_OWNER', ?, ?)
                    """,
                    (episode_id, rec.stage, escalation_msg, now),
                )
            return self.get_episode(episode_id)

        target = retry_target_stage or rec.stage
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE episodes
                SET stage = ?, retry_count = ?, updated_at = ?
                WHERE episode_id = ?
                """,
                (target, next_retry, now, episode_id),
            )
            conn.execute(
                """
                INSERT INTO stage_events (episode_id, from_stage, to_stage, note, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (episode_id, rec.stage, target, f"retry_{next_retry}: {reason}", now),
            )
        return self.get_episode(episode_id)

    def append_cost(self, entry: CostLedgerEntry) -> None:
        """Append validated atomic cost record to cost_ledger.jsonl."""
        with self.cost_ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(entry.model_dump_json() + "\n")

    def get_episode_spend_usd(self, episode_id: str) -> float:
        if not self.cost_ledger_path.exists():
            return 0.0
        total = 0.0
        with self.cost_ledger_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                if data.get("episode_id") == episode_id:
                    total += float(data.get("cost_usd", 0.0))
        return round(total, 6)

    def get_monthly_spend_usd(self, year_month: str | None = None) -> float:
        """Return total USD spend for YYYY-MM (defaults to current UTC month)."""
        if not self.cost_ledger_path.exists():
            return 0.0
        target_ym = year_month or datetime.now(timezone.utc).strftime("%Y-%m")
        total = 0.0
        with self.cost_ledger_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                ts_str = str(data.get("ts", ""))
                if ts_str.startswith(target_ym):
                    total += float(data.get("cost_usd", 0.0))
        return round(total, 6)
