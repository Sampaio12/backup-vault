import json
from pathlib import Path

import pytest

from backup_vault import Vault, VaultError


@pytest.fixture()
def src(tmp_path: Path) -> Path:
    d = tmp_path / "src"
    (d / "sub").mkdir(parents=True)
    (d / "a.txt").write_text("hello", encoding="utf-8")
    (d / "sub" / "b.txt").write_text("world", encoding="utf-8")
    (d / "dup.txt").write_text("hello", encoding="utf-8")
    return d


@pytest.fixture()
def vault(tmp_path: Path) -> Vault:
    return Vault.init(tmp_path / "vault")


def test_init_twice_fails(vault, tmp_path):
    with pytest.raises(VaultError):
        Vault.init(tmp_path / "vault")


def test_open_missing_vault(tmp_path):
    with pytest.raises(VaultError):
        Vault.open(tmp_path / "nope")


def test_snapshot_deduplicates_identical_content(vault, src):
    info = vault.snapshot(src)
    assert info.file_count == 3
    assert info.new_objects == 2


def test_second_snapshot_is_incremental(vault, src):
    vault.snapshot(src)
    (src / "a.txt").write_text("changed", encoding="utf-8")
    info2 = vault.snapshot(src)
    assert info2.new_objects == 1


def test_restore_roundtrip(vault, src, tmp_path):
    info = vault.snapshot(src)
    out = tmp_path / "out"
    n = vault.restore(info.snapshot_id, out)
    assert n == 3
    assert (out / "a.txt").read_text(encoding="utf-8") == "hello"
    assert (out / "sub" / "b.txt").read_text(encoding="utf-8") == "world"


def test_restore_refuses_existing_without_overwrite(vault, src, tmp_path):
    info = vault.snapshot(src)
    out = tmp_path / "out"
    vault.restore(info.snapshot_id, out)
    with pytest.raises(VaultError):
        vault.restore(info.snapshot_id, out)
    assert vault.restore(info.snapshot_id, out, overwrite=True) == 3


def test_diff_added_removed_changed(vault, src):
    s1 = vault.snapshot(src)
    (src / "a.txt").write_text("v2", encoding="utf-8")
    (src / "new.txt").write_text("new", encoding="utf-8")
    (src / "sub" / "b.txt").unlink()
    s2 = vault.snapshot(src)
    d = vault.diff(s1.snapshot_id, s2.snapshot_id)
    assert d.added == ["new.txt"]
    assert d.removed == ["sub/b.txt"]
    assert d.changed == ["a.txt"]
    assert d.unchanged == 1


def test_exclude_patterns(vault, src):
    (src / "skip.log").write_text("log", encoding="utf-8")
    info = vault.snapshot(src, excludes=["*.log"])
    assert info.file_count == 3


def test_verify_detects_corruption(vault, src):
    info = vault.snapshot(src)
    assert vault.verify(info.snapshot_id) == []
    manifest = json.loads((vault.snapshots_dir / f"{info.snapshot_id}.json").read_text())
    digest = manifest["files"]["a.txt"]["hash"]
    obj = vault.objects_dir / digest[:2] / digest
    obj.write_bytes(b"tampered")
    assert "a.txt" in vault.verify(info.snapshot_id)


def test_prune_and_gc(vault, src):
    ids = []
    for i in range(3):
        (src / "a.txt").write_text(f"v{i}", encoding="utf-8")
        ids.append(vault.snapshot(src).snapshot_id)
    removed = vault.prune(keep=1)
    assert removed == ids[:2]
    assert [s.snapshot_id for s in vault.list_snapshots()] == ids[2:]
    removed_obj, _ = vault.gc()
    assert removed_obj >= 2


def test_stats(vault, src):
    vault.snapshot(src)
    st = vault.stats()
    assert st["snapshots"] == 1
    assert st["objects"] == 2
    assert st["stored_bytes"] > 0


def test_list_snapshots_order(vault, src):
    a = vault.snapshot(src, label="first")
    b = vault.snapshot(src, label="second")
    assert [s.snapshot_id for s in vault.list_snapshots()] == [a.snapshot_id, b.snapshot_id]


def test_snapshot_rejects_path_traversal_label(vault, src, tmp_path):
    with pytest.raises(VaultError):
        vault.snapshot(src, label="../../outside")
    assert not (tmp_path / "outside.json").exists()


def test_restore_rejects_manifest_path_traversal(vault, src, tmp_path):
    info = vault.snapshot(src)
    manifest_path = vault.snapshots_dir / f"{info.snapshot_id}.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"] = {"../../escaped.txt": manifest["files"]["a.txt"]}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(VaultError, match="unsafe path"):
        vault.restore(info.snapshot_id, tmp_path / "restore")
    assert not (tmp_path / "escaped.txt").exists()


def test_restore_rejects_symlink_parent(vault, src, tmp_path):
    info = vault.snapshot(src)
    target = tmp_path / "restore"
    target.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (target / "sub").symlink_to(outside, target_is_directory=True)
    with pytest.raises(VaultError, match="symlink"):
        vault.restore(info.snapshot_id, target)
    assert not (outside / "b.txt").exists()


def test_manifest_rejects_invalid_object_digest(vault, src):
    info = vault.snapshot(src)
    manifest_path = vault.snapshots_dir / f"{info.snapshot_id}.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["a.txt"]["hash"] = "../../outside"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(VaultError, match="invalid object digest"):
        vault.verify(info.snapshot_id)


def test_snapshot_refuses_corrupt_existing_object(vault, src):
    info = vault.snapshot(src)
    manifest = json.loads((vault.snapshots_dir / f"{info.snapshot_id}.json").read_text())
    digest = manifest["files"]["a.txt"]["hash"]
    obj = vault.objects_dir / digest[:2] / digest
    obj.write_bytes(b"corrupted")
    with pytest.raises(VaultError, match="existing object is corrupted"):
        vault.snapshot(src)
