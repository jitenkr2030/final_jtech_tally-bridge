"""
JTech Tally Bridge - Backup utility

Creates a timestamped SQLite backup of the bridge database.

Usage:
    python scripts/backup.py                    # backup to data/backups/
    python scripts/backup.py --output /tmp/bk   # custom path
    python scripts/backup.py --keep 7           # keep last 7

Backups use SQLite's online backup API via `.backup()` command,
which doesn't lock the source DB. Safe to run while bridge is in use.

Tier: Pro (free for on-prem, since it's local-only)
"""

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from config.settings import DATABASE_PATH, BASE_DIR
from config.logging_config import get_logger

log = get_logger(__name__)


def create_backup(output_dir: Path = None, compress: bool = True) -> Path:
    """
    Create a timestamped backup of the SQLite DB.

    Returns: path to the backup file.
    """

    if output_dir is None:
        output_dir = BASE_DIR / "data" / "backups"
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    backup_path = output_dir / f"jtech_backup_{timestamp}.sqlite3"

    # Use SQLite's online backup API
    source = sqlite3.connect(str(DATABASE_PATH))
    dest = sqlite3.connect(str(backup_path))
    try:
        source.backup(dest)
    finally:
        dest.close()
        source.close()

    log.info("Backup created: %s (%s bytes)", backup_path, backup_path.stat().st_size)

    if compress:
        import tarfile
        compressed = backup_path.with_suffix(".sqlite3.tar.gz")
        with tarfile.open(compressed, "w:gz") as tar:
            tar.add(backup_path, arcname=backup_path.name)
        backup_path.unlink()
        log.info("Backup compressed: %s", compressed)
        return compressed

    return backup_path


def restore_backup(backup_path: Path):
    """Restore database from a backup file. Stops bridge first ideally."""

    backup_path = Path(backup_path)
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup not found: {backup_path}")

    # If compressed, extract first
    if backup_path.suffix == ".gz":
        import tarfile
        with tarfile.open(backup_path, "r:gz") as tar:
            members = tar.getmembers()
            if not members:
                raise ValueError("Backup archive is empty")
            tar.extract(members[0], path=backup_path.parent)
            extracted = backup_path.parent / members[0].name
    else:
        extracted = backup_path

    # Confirm overwrite
    print(f"WARNING: This will overwrite {DATABASE_PATH}")
    print(f"Source: {extracted}")
    confirm = input("Type 'yes' to continue: ")
    if confirm.lower() != "yes":
        print("Restore cancelled.")
        return

    # Make a current-state backup before overwriting
    if DATABASE_PATH.exists():
        emergency = DATABASE_PATH.with_suffix(
            f".pre_restore_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.sqlite3"
        )
        shutil.copy2(DATABASE_PATH, emergency)
        print(f"Pre-restore snapshot: {emergency}")

    shutil.copy2(extracted, DATABASE_PATH)
    print(f"Restored from {extracted}")


def prune_backups(output_dir: Path = None, keep: int = 7):
    """Delete old backups, keeping the most recent N."""

    if output_dir is None:
        output_dir = BASE_DIR / "data" / "backups"

    backups = sorted(
        output_dir.glob("jtech_backup_*"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    for old in backups[keep:]:
        old.unlink()
        log.info("Pruned old backup: %s", old)


def main():
    parser = argparse.ArgumentParser(description="Backup JTech Tally Bridge SQLite DB")
    parser.add_argument("--output", type=Path, default=None, help="Output directory")
    parser.add_argument("--keep", type=int, default=7, help="Keep last N backups")
    parser.add_argument("--no-compress", action="store_true")
    parser.add_argument("--restore", type=Path, help="Restore from backup file")
    args = parser.parse_args()

    if args.restore:
        restore_backup(args.restore)
        return

    path = create_backup(
        output_dir=args.output,
        compress=not args.no_compress,
    )
    prune_backups(output_dir=args.output, keep=args.keep)
    print(f"Backup: {path}")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    main()
