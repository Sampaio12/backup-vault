"""Core vault implementation with path-safe manifests and restores."""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .hashing import hash_file

VAULT_VERSION = 1
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SNAPSHOT_ID_RE = re.compile(r"^\d{8}-\d{6}(?:-[A-Za-z0-9][A-Za-z0-9._-]{0,63})?(?:-\d+)?$")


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
        if not v.config_path.is_file():
            raise VaultError(f"no vault found at {root} (run init first)")
        try:
            cfg = json.loads(v.config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise VaultError("vault config is unreadable or malformed") from exc
        if not isinstance(cfg, dict) or cfg.get("version") != VAULT_VERSION:
            raise VaultError("unsupported or invalid vault version")
        return v

    @staticmethod
    def _validate_snapshot_id(snapshot_id: str) -> None:
        if not isinstance(snapshot_id, str) or not _SNAPSHOT_ID_RE.fullmatch(snapshot_id):
            raise VaultError("invalid snapshot id")

    @staticmethod
    def _validate_relative_path(rel: str) -> PurePosixPath:
        if not isinstance(rel, str) or not rel or "\\" in rel or ":" in rel:
            raise VaultError("invalid path in snapshot manifest")
        path = PurePosixPath(rel)
        if path.is_absolute() or path.as_posix() != rel or any(part in ("", ".", "..") for part in path.parts):
            raise VaultError("unsafe path in snapshot manifest")
        return path

    def _object_path(self, digest: str) -> Path:
        if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
            raise VaultError("invalid object digest in snapshot manifest")
        return self.objects_dir / digest[:2] / digest

    def _validate_manifest(self, manifest: dict, snapshot_id: str) -> dict:
        if not isinstance(manifest, dict) or not isinstance(manifest.get("info"), dict):
            raise VaultError("invalid snapshot manifest structure")
        if manifest["info"].get("snapshot_id") != snapshot_id:
            raise VaultError("snapshot manifest id mismatch")
        files = manifest.get("files")
        if not isinstance(files, dict):
            raise VaultError("invalid files map in snapshot manifest")
        for rel, meta in files.items():
            self._validate_relative_path(rel)
            if not isinstance(meta, dict):
                raise VaultError(f"invalid metadata for path: {rel}")
            digest = meta.get("hash")
            self._object_path(digest)
            size = meta.get("size")
            mtime = meta.get("mtime")
            if isinstance(size, bool) or not isinstance(size, int) or size < 0:
                raise VaultError(f"invalid size for path: {rel}")
            if isinstance(mtime, bool) or not isinstance(mtime, (int, float)):
                raise VaultError(f"invalid mtime for path: {rel}")
        return manifest

    def _store_object(self, src: Path, digest: str) -> bool:
        dest = self._object_path(digest)
        if dest.exists():
            if hash_file(dest) != digest:
                raise VaultError(f"existing object is corrupted: {digest}")
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".object-", suffix=".tmp", dir=dest.parent)
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            shutil.copyfile(src, tmp)
            if hash_file(tmp) != digest:
                raise VaultError(f"source changed while snapshotting: {src}")
            with tmp.open("rb") as fh:
                os.fsync(fh.fileno())
            os.replace(tmp, dest)
            return True
        finally:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass

    def snapshot(self, source: Path, label: str | None = None,
                 excludes: list[str] | None = None) -> SnapshotInfo:
        source = Path(source)
        if not source.is_dir():
            raise VaultError(f"source is not a directory: {source}")
        if label is not None and (
            not isinstance(label, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", label)
        ):
            raise VaultError("label must be 1-64 safe characters: letters, digits, dot, underscore, hyphen")
        excludes = excludes or []
        stamp = time.strftime("%Y%m%d-%H%M%S")
        snapshot_id = f"{stamp}-{label}" if label else stamp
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
            stat = path.stat()
            files[rel] = {"hash": digest, "size": stat.st_size, "mtime": stat.st_mtime}

        info = SnapshotInfo(snapshot_id, time.time(), str(source.resolve()),
                            len(files), total_bytes := sum(meta["size"] for meta in files.values()),
                            new_objects)
        manifest = {"info": info.to_dict(), "files": files}
        manifest_path = self.snapshots_dir / f"{snapshot_id}.json"
        fd, tmp_name = tempfile.mkstemp(prefix=".manifest-", suffix=".tmp", dir=self.snapshots_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(manifest, fh, indent=2, sort_keys=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, manifest_path)
        finally:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass
        return info

    def _load_manifest(self, snapshot_id: str) -> dict:
        self._validate_snapshot_id(snapshot_id)
        p = self.snapshots_dir / f"{snapshot_id}.json"
        if not p.is_file():
            raise VaultError(f"snapshot not found: {snapshot_id}")
        try:
            manifest = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise VaultError(f"snapshot manifest is unreadable: {snapshot_id}") from exc
        return self._validate_manifest(manifest, snapshot_id)

    def list_snapshots(self) -> list[SnapshotInfo]:
        out = []
        for p in self.snapshots_dir.glob("*.json"):
            m = self._load_manifest(p.stem)
            i = m["info"]
            try:
                out.append(SnapshotInfo(i["snapshot_id"], i["created_at"],
                                        i["source"], i["file_count"],
                                        i["total_bytes"], i.get("new_objects", 0)))
            except (KeyError, TypeError) as exc:
                raise VaultError(f"invalid snapshot metadata: {p.name}") from exc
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
        bad = []
        files = self._load_manifest(snapshot_id)["files"]
        for rel, meta in files.items():
            obj = self._object_path(meta["hash"])
            if not obj.is_file() or obj.is_symlink() or hash_file(obj) != meta["hash"]:
                bad.append(rel)
        return bad

    def restore(self, snapshot_id: str, target: Path,
                overwrite: bool = False) -> int:
        target = Path(target)
        if target.is_symlink():
            raise VaultError("restore target must not be a symlink")
        files = self._load_manifest(snapshot_id)["files"]
        bad = self.verify(snapshot_id)
        if bad:
            raise VaultError(f"vault is corrupted, refusing restore: {bad[:5]}")
        try:
            target.mkdir(parents=True, exist_ok=True)
            root = target.resolve()
            destinations: list[tuple[Path, Path]] = []
            for rel in files:
                rel_path = self._validate_relative_path(rel)
                parent = root
                for part in rel_path.parts[:-1]:
                    parent = parent / part
                    if parent.is_symlink():
                        raise VaultError(f"symlink in restore path: {parent}")
                    parent.mkdir(exist_ok=True)
                    if not parent.is_dir() or not parent.resolve().is_relative_to(root):
                        raise VaultError(f"unsafe restore directory: {parent}")
                dest = parent / rel_path.parts[-1]
                if dest.is_symlink():
                    raise VaultError(f"refusing to overwrite symlink: {dest}")
                if dest.exists() and not overwrite:
                    raise VaultError(f"target already exists: {dest} (use overwrite)")
                destinations.append((dest, self._object_path(files[rel]["hash"])))

            staged: list[tuple[Path, Path]] = []
            try:
                for dest, obj in destinations:
                    fd, tmp_name = tempfile.mkstemp(prefix=".restore-", suffix=".tmp", dir=dest.parent)
                    tmp = Path(tmp_name)
                    with os.fdopen(fd, "wb") as out, obj.open("rb") as src:
                        shutil.copyfileobj(src, out)
                        out.flush()
                        os.fsync(out.fileno())
                    staged.append((tmp, dest))
                for tmp, dest in staged:
                    if overwrite:
                        os.replace(tmp, dest)
                    else:
                        try:
                            os.link(tmp, dest)
                        except FileExistsError as exc:
                            raise VaultError(f"target already exists: {dest} (use overwrite)") from exc
                        finally:
                            try:
                                tmp.unlink()
                            except FileNotFoundError:
                                pass
            finally:
                for tmp, _ in staged:
                    try:
                        tmp.unlink()
                    except FileNotFoundError:
                        pass
        except OSError as exc:
            raise VaultError(f"restore failed safely: {exc}") from exc
        return len(destinations)

    def prune(self, keep: int) -> list[str]:
        if isinstance(keep, bool) or not isinstance(keep, int) or keep < 0:
            raise VaultError("keep must be an integer >= 0")
        snaps = self.list_snapshots()
        removed = []
        for info in snaps[: max(0, len(snaps) - keep)]:
            (self.snapshots_dir / f"{info.snapshot_id}.json").unlink()
            removed.append(info.snapshot_id)
        return removed

    def gc(self) -> tuple[int, int]:
        referenced = set()
        for info in self.list_snapshots():
            for meta in self._load_manifest(info.snapshot_id)["files"].values():
                referenced.add(meta["hash"])
        removed, freed = 0, 0
        for obj in self.objects_dir.rglob("*"):
            if obj.is_file() and not obj.is_symlink() and obj.name not in referenced:
                freed += obj.stat().st_size
                obj.unlink()
                removed += 1
        return removed, freed

    def stats(self) -> dict:
        snaps = self.list_snapshots()
        objects = [p for p in self.objects_dir.rglob("*") if p.is_file() and not p.is_symlink()]
        stored = sum(p.stat().st_size for p in objects)
        logical = snaps[-1].total_bytes if snaps else 0
        return {
            "snapshots": len(snaps),
            "objects": len(objects),
            "stored_bytes": stored,
            "latest_snapshot_bytes": logical,
            "vault_path": str(self.root.resolve()),
        }
