"""Command-line interface for backup-vault."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .vault import Vault, VaultError


def _human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="backup-vault",
                                description="Incremental, content-addressable local backups.")
    p.add_argument("--vault", required=True, help="path to the vault directory")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create a new vault")
    snap = sub.add_parser("snapshot", help="snapshot a directory")
    snap.add_argument("source")
    snap.add_argument("--label", default=None)
    snap.add_argument("--exclude", action="append", default=[],
                      help="glob pattern to exclude (repeatable)")

    sub.add_parser("list", help="list snapshots")

    d = sub.add_parser("diff", help="diff two snapshots")
    d.add_argument("older")
    d.add_argument("newer")

    v = sub.add_parser("verify", help="verify a snapshot's objects")
    v.add_argument("snapshot")

    r = sub.add_parser("restore", help="restore a snapshot")
    r.add_argument("snapshot")
    r.add_argument("target")
    r.add_argument("--overwrite", action="store_true")

    pr = sub.add_parser("prune", help="keep only the newest N snapshots")
    pr.add_argument("--keep", type=int, required=True)

    sub.add_parser("gc", help="delete objects no snapshot references")
    sub.add_parser("stats", help="vault statistics as JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            Vault.init(Path(args.vault))
            print(f"Vault created at {args.vault}")
            return 0

        vault = Vault.open(Path(args.vault))

        if args.command == "snapshot":
            info = vault.snapshot(Path(args.source), label=args.label,
                                  excludes=args.exclude)
            print(f"Snapshot {info.snapshot_id}: {info.file_count} files, "
                  f"{_human(info.total_bytes)}, {info.new_objects} new objects")
        elif args.command == "list":
            for s in vault.list_snapshots():
                print(f"{s.snapshot_id}  files={s.file_count}  "
                      f"size={_human(s.total_bytes)}  source={s.source}")
        elif args.command == "diff":
            d = vault.diff(args.older, args.newer)
            for rel in d.added:
                print(f"+ {rel}")
            for rel in d.removed:
                print(f"- {rel}")
            for rel in d.changed:
                print(f"~ {rel}")
            print(f"({d.unchanged} unchanged)")
        elif args.command == "verify":
            bad = vault.verify(args.snapshot)
            if bad:
                print("CORRUPTED/MISSING:")
                for rel in bad:
                    print(f"  {rel}")
                return 1
            print(f"Snapshot {args.snapshot} OK")
        elif args.command == "restore":
            n = vault.restore(args.snapshot, Path(args.target),
                              overwrite=args.overwrite)
            print(f"Restored {n} files to {args.target}")
        elif args.command == "prune":
            removed = vault.prune(args.keep)
            print(f"Removed {len(removed)} snapshot(s): {', '.join(removed) or '-'}")
            removed_obj, freed = vault.gc()
            print(f"GC: removed {removed_obj} objects, freed {_human(freed)}")
        elif args.command == "gc":
            removed_obj, freed = vault.gc()
            print(f"Removed {removed_obj} objects, freed {_human(freed)}")
        elif args.command == "stats":
            print(json.dumps(vault.stats(), indent=2))
        return 0
    except VaultError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
