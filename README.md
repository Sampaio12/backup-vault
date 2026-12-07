# backup-vault

**Incremental, content-addressable local backups with verified restore — pure Python, zero dependencies.**

`backup-vault` snapshots a directory into a *vault*. Every file is stored once,
addressed by its SHA-256 hash. A second snapshot of a mostly-unchanged tree
costs almost nothing: unchanged files point at objects that already exist.
Restores are verified — a corrupted or missing object blocks the restore
instead of silently producing bad data.

> 🇧🇷 Versão em português: [README-pt.md](README-pt.md)

## Why it exists

Copying a whole folder every day wastes disk and gives you no proof the copy
is intact. `backup-vault` borrows the core ideas of systems like restic and
git — content addressing, deduplication, manifests — in ~400 lines of
readable, dependency-free Python you can audit in one sitting.

## Features

- **Content-addressable store** — files live at `objects/<aa>/<sha256>`
- **Deduplication** — identical content is stored exactly once, across all snapshots
- **Incremental snapshots** — only new/changed content consumes new space
- **Verified restore** — every object is re-hashed before a restore proceeds
- **Snapshot diff** — added / removed / changed / unchanged between any two snapshots
- **Prune + garbage collection** — keep the newest N snapshots, reclaim orphaned objects
- **Exclude patterns** — glob-based, per snapshot
- **Library + CLI** — use it from Python or from the shell/cron
- **Zero dependencies** — standard library only, Python 3.10+

## Quick start

```bash
pip install .

# create a vault (an external drive, a second disk, anywhere)
python -m backup_vault --vault /mnt/backup/my-vault init

# snapshot a directory
python -m backup_vault --vault /mnt/backup/my-vault snapshot ~/Documents --label daily

# change some files, snapshot again — only the changes take new space
python -m backup_vault --vault /mnt/backup/my-vault snapshot ~/Documents --label daily2

# inspect
python -m backup_vault --vault /mnt/backup/my-vault list
python -m backup_vault --vault /mnt/backup/my-vault diff <id-1> <id-2>
python -m backup_vault --vault /mnt/backup/my-vault stats

# verify integrity, then restore
python -m backup_vault --vault /mnt/backup/my-vault verify <id-2>
python -m backup_vault --vault /mnt/backup/my-vault restore <id-2> ~/Documents-restored

# housekeeping: keep the newest 7 snapshots and reclaim space
python -m backup_vault --vault /mnt/backup/my-vault prune --keep 7
```

Installed as a package, the same commands are available as `backup-vault ...`.

## How it works

```
<vault>/
  config.json
  objects/ab/ab12cd...   # file contents, named by their SHA-256
  snapshots/20261207-090000-daily.json   # manifest: path -> {hash, size, mtime}
```

A snapshot is just a manifest. Storing a file means hashing it and copying it
into the object store **only if that hash is not already there**. Restore
re-hashes every referenced object first and refuses to run if anything is
missing or corrupted.

## Library usage

```python
from pathlib import Path
from backup_vault import Vault

vault = Vault.init(Path("/mnt/backup/my-vault"))   # or Vault.open(...)
info = vault.snapshot(Path.home() / "Documents", label="daily")
print(info.snapshot_id, info.new_objects, "new objects")
vault.restore(info.snapshot_id, Path("/tmp/restore"))
```

## Examples

- [`examples/daily_backup.py`](examples/daily_backup.py) — cron-friendly daily snapshot + prune
- [`examples/verify_all.py`](examples/verify_all.py) — integrity-check every snapshot

## Tests

```bash
pip install pytest
python -m pytest -q   # 14 tests: dedup, incrementality, diff, corruption, prune/GC, CLI
```

## Safety notes

- A vault protects against accidental deletion and silent corruption
  *detection*, but keep a copy on a **different physical device** — a vault on
  the same disk dies with the disk.
- This tool backs up your own files. It does not encrypt; if you need
  encryption at rest, put the vault on an encrypted volume.

## License

MIT — © 2026 Marcelo Sampaio. See [LICENSE](LICENSE).
