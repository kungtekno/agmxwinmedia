"""Google Drive Vault sync, local LRU cache manager, and verify-before-prune archive workflow."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from engine.schemas.brand import VaultManifest
from engine.schemas.governance import DriveArchiveEntry, DriveArchiveReceipt
from pipelines.crypto import sha256_file


class DriveBackend(Protocol):
    """Abstract storage backend for Google Drive operations."""

    def upload_file(self, local_path: Path, remote_path: str) -> str:
        """Upload local_path to remote_path and return remote drive_file_id."""
        ...

    def download_file(self, remote_path: str, local_dest: Path) -> None:
        """Download remote_path into local_dest."""
        ...

    def remote_sha256(self, remote_path: str) -> str | None:
        """Return remote SHA-256 hex digest if file exists, else None."""
        ...


class RcloneDriveBackend:
    """Production Google Drive backend powered by rclone CLI."""

    def __init__(self, remote_root: str = "gdrive:MXWIN_Media") -> None:
        self.remote_root = remote_root.rstrip("/")

    def _full_remote(self, remote_path: str) -> str:
        return f"{self.remote_root}/{remote_path.lstrip('/')}"

    def upload_file(self, local_path: Path, remote_path: str) -> str:
        target = self._full_remote(remote_path)
        subprocess.run(["rclone", "copyto", str(local_path), target], check=True)
        out = subprocess.check_output(
            ["rclone", "lsjson", "--hash", "--stat", target], text=True
        )
        meta = json.loads(out)
        return str(meta.get("ID") or target)

    def download_file(self, remote_path: str, local_dest: Path) -> None:
        local_dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["rclone", "copyto", self._full_remote(remote_path), str(local_dest)], check=True)

    def remote_sha256(self, remote_path: str) -> str | None:
        target = self._full_remote(remote_path)
        proc = subprocess.run(
            ["rclone", "lsjson", "--hash", "--hash-type", "sha256", "--stat", target],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            return None
        meta = json.loads(proc.stdout)
        return meta.get("Hashes", {}).get("sha256")


class LocalDirectoryDriveBackend:
    """Deterministic local filesystem stand-in for Google Drive used in tests and offline verification."""

    def __init__(self, mirror_root: str | Path) -> None:
        self.mirror_root = Path(mirror_root)
        self.mirror_root.mkdir(parents=True, exist_ok=True)

    def _target(self, remote_path: str) -> Path:
        return self.mirror_root / remote_path.lstrip("/")

    def upload_file(self, local_path: Path, remote_path: str) -> str:
        dest = self._target(remote_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local_path, dest)
        return f"mock_drive_id:{remote_path.lstrip('/')}"

    def download_file(self, remote_path: str, local_dest: Path) -> None:
        src = self._target(remote_path)
        if not src.exists():
            raise FileNotFoundError(f"Remote asset not found: {remote_path}")
        local_dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, local_dest)

    def remote_sha256(self, remote_path: str) -> str | None:
        dest = self._target(remote_path)
        if not dest.exists():
            return None
        return sha256_file(dest)


class LRUCacheManager:
    """Manages bounded local LRU cache for reusable 01_Brand_Vault assets."""

    def __init__(self, cache_dir: str | Path, max_bytes: int) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max_bytes

    def ensure_vault_assets(
        self, manifest: VaultManifest, backend: DriveBackend
    ) -> dict[str, Path]:
        resolved: dict[str, Path] = {}
        for entry in manifest.assets:
            local_file = self.cache_dir / manifest.brand_id / entry.relative_path
            if local_file.exists() and sha256_file(local_file) == entry.sha256:
                os.utime(local_file, None)
                resolved[entry.asset_id] = local_file
                continue

            remote_rel = f"01_Brand_Vault/{manifest.brand_id}/{entry.relative_path}"
            backend.download_file(remote_rel, local_file)
            actual_hash = sha256_file(local_file)
            if actual_hash != entry.sha256:
                local_file.unlink(missing_ok=True)
                raise ValueError(
                    f"Vault checksum mismatch for '{entry.asset_id}': "
                    f"expected {entry.sha256}, got {actual_hash}"
                )
            os.utime(local_file, None)
            resolved[entry.asset_id] = local_file

        self.evict_if_needed(protected=set(resolved.values()))
        return resolved

    def evict_if_needed(self, protected: set[Path] | None = None) -> list[Path]:
        protected_resolved = {p.resolve() for p in (protected or set())}
        files = [p for p in self.cache_dir.rglob("*") if p.is_file()]
        total = sum(p.stat().st_size for p in files)
        if total <= self.max_bytes:
            return []

        # Sort oldest atime/mtime first
        files.sort(key=lambda p: (p.stat().st_atime, p.stat().st_mtime))
        evicted: list[Path] = []
        for path in files:
            if total <= self.max_bytes:
                break
            if path.resolve() in protected_resolved:
                continue
            size = path.stat().st_size
            path.unlink(missing_ok=True)
            total -= size
            evicted.append(path)
        return evicted


def archive_episode_bundle(
    episode_id: str,
    brand_id: str,
    local_files: list[Path],
    backend: DriveBackend,
    year_month: str | None = None,
) -> DriveArchiveReceipt:
    """Upload episode outputs to 02_Published and verify remote SHA-256 checksums."""
    ym = year_month or datetime.now(timezone.utc).strftime("%Y-%m")
    entries: list[DriveArchiveEntry] = []

    for local_path in local_files:
        if not local_path.exists():
            raise FileNotFoundError(f"Cannot archive missing file: {local_path}")
        local_hash = sha256_file(local_path)
        remote_rel = f"02_Published/{brand_id}/{ym}/{episode_id}/{local_path.name}"
        drive_id = backend.upload_file(local_path, remote_rel)
        remote_hash = backend.remote_sha256(remote_rel)
        if remote_hash != local_hash:
            raise RuntimeError(
                f"Remote verification failed for {local_path.name}: "
                f"local={local_hash} remote={remote_hash}"
            )
        entries.append(
            DriveArchiveEntry(
                local_path=str(local_path),
                remote_path=remote_rel,
                drive_file_id=drive_id,
                local_sha256=local_hash,
                remote_sha256=remote_hash,
                size_bytes=local_path.stat().st_size,
            )
        )

    return DriveArchiveReceipt(
        episode_id=episode_id,
        brand_id=brand_id,
        archived_at=datetime.now(timezone.utc),
        entries=entries,
    )
