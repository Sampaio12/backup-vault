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
    (d / "dup.txt").write_text("hello", encoding="utf-8")  # same content as a.txt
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
    # a.txt and dup.txt share one object -> only 2 new objects
    assert info.new_objects == 2


def test_second_snapshot_is_incremental(vault, src):
    vault.snapshot(src)
    (src / "a.txt").write_text("changed", encoding="utf-8")
    info2 = vault.snapshot(src)
    assert info2.new_objects == 1  # only the changed file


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
    assert d.unchanged == 1  # dup.txt


def test_exclude_patterns(vault, src):
    (src / "skip.log").write_text("log", encoding="utf-8")
    info = vault.snapshot(src, excludes=["*.log"])
    assert info.file_count == 3


def test_verify_detects_corruption(vault, src):
    info = vault.snapshot(src)
    assert vault.verify(info.snapshot_id) == []
    manifest = json.loads(
        (vault.snapshots_dir / f"{info.snapshot_id}.json").read_text())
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
    assert removed_obj >= 2  # the two superseded versions of a.txt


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
