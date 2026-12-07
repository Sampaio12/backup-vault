# Design notes

## Content addressing
Objects are named by the SHA-256 of their contents. Two files with the same
bytes — in the same snapshot or in different snapshots — are the same object.
This gives deduplication and incrementality for free, and makes integrity
checking trivial: re-hash and compare with the name.

## Manifests
A snapshot is a JSON manifest mapping relative paths to `{hash, size, mtime}`.
Manifests are tiny, human-readable, and diffable, which makes `diff`,
`verify`, and debugging straightforward.

## Failure model
- Object writes go to a `.tmp` file and are atomically renamed into place, so
  an interrupted snapshot never leaves a half-written object under a valid name.
- Restore verifies the whole snapshot before writing anything.
- Prune removes manifests only; `gc` reclaims objects afterwards, so a prune
  can never destroy data a remaining snapshot still references.

## Limitations (deliberate)
- No encryption, no compression, no remote transport — keep the tool small,
  auditable, and dependency-free. Compose with other tools (rclone, restic,
  an encrypted volume) when you need those layers.
- Symlinks are skipped rather than followed, to avoid backing up outside the
  source tree by accident.
