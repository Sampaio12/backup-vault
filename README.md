# backup-vault

**Incremental, content-addressable local backups with verified restore — pure Python, zero dependencies.**

`backup-vault` snapshots a directory into a vault. Every file is stored once,
addressed by its SHA-256 hash. A second snapshot of a mostly-unchanged tree
stores only new or changed content. Restores validate the complete manifest
and every referenced object before writing.

> 🇧🇷 Versão em português: [README-pt.md](README-pt.md)

## Features

- **Content-addressable store** — files live at `objects/<aa>/<sha256>`
- **Deduplication** — identical content is stored once across snapshots
- **Incremental snapshots** — only new/changed content consumes new space
- **Verified restore** — objects are re-hashed before restore
- **Manifest validation** — unsafe relative paths and invalid object digests are rejected
- **Restore path protection** — path traversal and symlinked restore directories are rejected
- **Snapshot diff** — added / removed / changed / unchanged between snapshots
- **Prune + garbage collection** — keep newest N snapshots and reclaim orphaned objects
- **Exclude patterns** — glob-based, per snapshot
- **Library + CLI** — use it from Python or shell/cron
- **Zero dependencies** — standard library only, Python 3.10+

## Quick start

```bash
pip install .

python -m backup_vault --vault /mnt/backup/my-vault init
python -m backup_vault --vault /mnt/backup/my-vault snapshot ~/Documents --label daily
python -m backup_vault --vault /mnt/backup/my-vault list
python -m backup_vault --vault /mnt/backup/my-vault verify <snapshot-id>
python -m backup_vault --vault /mnt/backup/my-vault restore <snapshot-id> ~/Documents-restored
python -m backup_vault --vault /mnt/backup/my-vault prune --keep 7
```

Installed as a package, the same commands are available as `backup-vault ...`.

## How it works

```
<vault>/
  config.json
  objects/ab/ab12cd...                 # file contents, named by SHA-256
  snapshots/20261207-090000-daily.json # manifest: relative path -> hash/size/mtime
```

A snapshot is a JSON manifest. Files with identical content share an object.
Restore rejects malformed manifests, path traversal, symlinked parent
directories, invalid object hashes, and missing or corrupted objects.

## Library usage

```python
from pathlib import Path
from backup_vault import Vault

vault = Vault.init(Path("/mnt/backup/my-vault"))
info = vault.snapshot(Path.home() / "Documents", label="daily")
print(info.snapshot_id, info.new_objects, "new objects")
vault.restore(info.snapshot_id, Path("/tmp/restore"))
```

## Tests

```bash
pip install pytest
python -m pytest -q
```

## Safety notes

- This tool detects accidental corruption but does **not** cryptographically
  authenticate manifests against a malicious party who can modify the vault.
  Protect the vault directory with OS permissions.
- Keep a copy on a **different physical device** — a vault on the same disk
  dies with that disk.
- The tool does not encrypt. Use an encrypted volume for confidentiality at rest.
- Restore rejects unsafe manifest paths and symlinked destination parents.
  Do not share a writable vault with untrusted users.

## License

MIT — © 2026 Marcelo Sampaio. See [LICENSE](LICENSE).
