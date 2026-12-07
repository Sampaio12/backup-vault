"""Core vault implementation.

A vault is a plain directory:

    <vault>/
      config.json
      objects/<aa>/<full-sha256>     # file contents, stored once per hash
      snapshots/<snapshot-id>.json   # manifest: path -> {hash, size, mtime}

Snapshots are incremental by construction: unchanged files hash to an
object that already exists, so only new/changed content consumes space.
"""
from __future__ import annotations

import fnmatch
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from .hashing import hash_file

VAULT_VERSION = 1


class VaultError(Exception):
    pass


@dataclass
class SnapshotInfo:
    snapshot_id: str
    created_at: float
    source: str
    file_count: int
    total_bytes: int
    new_objects: int = 0

    def to_dict(self) -> dict:
        return {
            "snapshot_id": self.snapshot_id,
            "created_at": self.created_at,
            "source": self.source,
            "file_count": self.file_count,
            "total_bytes": self.total_bytes,
            "new_objects": self.new_objects,
        }


@dataclass
class DiffResult:
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unchanged: int = 0


class Vault:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.objects_dir = self.root / "objects"
        self.snapshots_dir = self.root / "snapshots"
        self.config_path = self.root / "config.json"

    # ------------------------------------------------------------------
    @classmethod
    def init(cls, root: Path) -> "Vault":
        root = Path(root)
        if (root / "config.json").exists():
            raise VaultError(f"vault already exists at {root}")
        (root / "objects").mkdir(parents=True, exist_ok=True)
        (root / "snapshots").mkdir(parents=True, exist_ok=True)
        cfg = {"version": VAULT_VERSION, "created_at": time.time()}
        (root / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        return cls(root)

    @classmethod
    def open(cls, root: Path) -> "Vault":
        v = cls(root)
        if not v.config_path.exists():
            raise VaultError(f"no vault found at {root} (run init first)")
        return v

    # ------------------------------------------------------------------
    def _object_path(self, digest: str) -> Path:
        return self.objects_dir / digest[:2] / digest

    def _store_object(self, src: Path, digest: str) -> bool:
        dest = self._object_path(digest)
        if dest.exists():
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
        return True

    # ------------------------------------------------------------------
    def snapshot(self, source: Path, label: str | None = None,
                 excludes: list[str] | None = None) -> SnapshotInfo:
        source = Path(source)
        if not source.is_dir():
            raise VaultError(f"source is not a directory: {source}")
        excludes = excludes or []
        stamp = time.strftime("%Y%m%d-%H%M%S")
        snapshot_id = f"{stamp}-{label}" if label else stamp
        # guarantee uniqueness within the same second
        base, n = snapshot_id, 1
        while (self.snapshots_dir / f"{snapshot_id}.json").exists():
            n += 1
            snapshot_id = f"{base}-{n}"

        files: dict[str, dict] = {}
        new_objects = 0
        total_bytes = 0
        for path in sorted(source.rglob("*")):
            rel = path.relative_to(source).as_posix()
            if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(path.name, pat)
                   for pat in excludes):
                continue
            if path.is_symlink() or not path.is_file():
                continue
            digest = hash_file(path)
            if self._store_object(path, digest):
                new_objects += 1
            size = path.stat().st_size
            files[rel] = {"hash": digest, "size": size,
                          "mtime": path.stat().st_mtime}
            total_bytes += size

        info = SnapshotInfo(snapshot_id, time.time(), str(source.resolve()),
                            len(files), total_bytes, new_objects)
        manifest = {"info": info.to_dict(), "files": files}
        (self.snapshots_dir / f"{snapshot_id}.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
        return info

    # ------------------------------------------------------------------
    def _load_manifest(self, snapshot_id: str) -> dict:
        p = self.snapshots_dir / f"{snapshot_id}.json"
        if not p.exists():
            raise VaultError(f"snapshot not found: {snapshot_id}")
        return json.loads(p.read_text(encoding="utf-8"))

    def list_snapshots(self) -> list[SnapshotInfo]:
        out = []
        for p in self.snapshots_dir.glob("*.json"):
            m = json.loads(p.read_text(encoding="utf-8"))
            i = m["info"]
            out.append(SnapshotInfo(i["snapshot_id"], i["created_at"],
                                    i["source"], i["file_count"],
                                    i["total_bytes"], i.get("new_objects", 0)))
        # chronological order (filename order breaks for same-second snapshots)
        out.sort(key=lambda s: (s.created_at, s.snapshot_id))
        return out

    def diff(self, older: str, newer: str) -> DiffResult:
        a = self._load_manifest(older)["files"]
        b = self._load_manifest(newer)["files"]
        result = DiffResult()
        for rel in sorted(set(b) - set(a)):
            result.added.append(rel)
        for rel in sorted(set(a) - set(b)):
            result.removed.append(rel)
        for rel in sorted(set(a) & set(b)):
            if a[rel]["hash"] != b[rel]["hash"]:
                result.changed.append(rel)
            else:
                result.unchanged += 1
        return result

    def verify(self, snapshot_id: str) -> list[str]:
        """Return list of corrupted/missing paths (empty = healthy)."""
        bad = []
        files = self._load_manifest(snapshot_id)["files"]
        for rel, meta in files.items():
            obj = self._object_path(meta["hash"])
            if not obj.exists() or hash_file(obj) != meta["hash"]:
                bad.append(rel)
        return bad

    def restore(self, snapshot_id: str, target: Path,
                overwrite: bool = False) -> int:
        target = Path(target)
        files = self._load_manifest(snapshot_id)["files"]
        bad = self.verify(snapshot_id)
        if bad:
            raise VaultError(f"vault is corrupted, refusing restore: {bad[:5]}")
        count = 0
        for rel, meta in files.items():
            dest = target / rel
            if dest.exists() and not overwrite:
                raise VaultError(f"target already exists: {dest} (use overwrite)")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self._object_path(meta["hash"]), dest)
            count += 1
        return count

    def prune(self, keep: int) -> list[str]:
        if keep < 0:
            raise VaultError("keep must be >= 0")
        snaps = self.list_snapshots()
        removed = []
        for info in snaps[: max(0, len(snaps) - keep)]:
            (self.snapshots_dir / f"{info.snapshot_id}.json").unlink()
            removed.append(info.snapshot_id)
        return removed

    def gc(self) -> tuple[int, int]:
        """Delete objects no snapshot references. Returns (removed, bytes)."""
        referenced = set()
        for info in self.list_snapshots():
            for meta in self._load_manifest(info.snapshot_id)["files"].values():
                referenced.add(meta["hash"])
        removed, freed = 0, 0
        for obj in self.objects_dir.rglob("*"):
            if obj.is_file() and obj.name not in referenced:
                freed += obj.stat().st_size
                obj.unlink()
                removed += 1
        return removed, freed

    def stats(self) -> dict:
        snaps = self.list_snapshots()
        objects = [p for p in self.objects_dir.rglob("*") if p.is_file()]
        stored = sum(p.stat().st_size for p in objects)
        logical = snaps[-1].total_bytes if snaps else 0
        return {
            "snapshots": len(snaps),
            "objects": len(objects),
            "stored_bytes": stored,
            "latest_snapshot_bytes": logical,
            "vault_path": str(self.root.resolve()),
        }
