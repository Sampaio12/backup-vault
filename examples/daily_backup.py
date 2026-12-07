"""Cron-friendly daily backup: snapshot a folder, keep the newest 7 snapshots.

Usage: python examples/daily_backup.py <source> <vault>
Cron:  0 3 * * *  python /path/examples/daily_backup.py ~/Documents /mnt/backup/vault
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backup_vault import Vault  # noqa: E402


def main() -> int:
    source, vault_path = Path(sys.argv[1]), Path(sys.argv[2])
    vault = Vault.open(vault_path) if (vault_path / "config.json").exists() \
        else Vault.init(vault_path)
    info = vault.snapshot(source, label="daily", excludes=["*.tmp", "*.log"])
    print(f"{info.snapshot_id}: {info.file_count} files, {info.new_objects} new objects")
    removed = vault.prune(keep=7)
    if removed:
        vault.gc()
        print(f"pruned: {', '.join(removed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
