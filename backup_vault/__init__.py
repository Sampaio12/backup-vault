"""backup-vault: incremental, content-addressable local backups."""

__version__ = "1.0.0"
__author__ = "Marcelo Sampaio"

from .vault import Vault, SnapshotInfo, VaultError

__all__ = ["Vault", "SnapshotInfo", "VaultError", "__version__"]
