"""Verify the integrity of every snapshot in a vault.

Usage: python examples/verify_all.py <vault>
Exit code 1 if any snapshot has missing/corrupted objects.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backup_vault import Vault  # noqa: E402


def main() -> int:
    vault = Vault.open(Path(sys.argv[1]))
    bad_total = 0
    for snap in vault.list_snapshots():
        bad = vault.verify(snap.snapshot_id)
        status = "OK" if not bad else f"CORRUPTED: {bad}"
        print(f"{snap.snapshot_id}: {status}")
        bad_total += len(bad)
    return 1 if bad_total else 0


if __name__ == "__main__":
    raise SystemExit(main())
