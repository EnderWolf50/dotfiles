import filecmp
import hashlib
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

BACKUP_ROOT = Path.home() / ".local/state/config-backups"
BACKUP_KEEP, BACKUP_DAYS = 5, 30


def backup_folders():
    """Yield (origin, folder, backups newest first) for every file that has a folder in BACKUP_ROOT."""
    for record in sorted(BACKUP_ROOT.glob("*/origin.txt")):
        backups = [b for b in record.parent.iterdir() if re.match(r"\d{8}-\d{6}-\d{6}-", b.name)]
        yield record.read_text(encoding="utf-8").strip(), record.parent, sorted(backups, reverse=True)


def delete_backup(backup):
    """Delete a backup; False when Windows refuses because another agent has it open. The next prune retries."""
    try:
        backup.unlink(missing_ok=True)
        return True
    except PermissionError as error:
        print(f"backup kept, still in use: {error}", file=sys.stderr)
        return False


def prune_backups(now=None):
    """Keep each file's BACKUP_KEEP newest backups and delete any older than BACKUP_DAYS. Returns the deleted paths."""
    oldest = (now or datetime.now()) - timedelta(days=BACKUP_DAYS)
    return [backup for _, _, backups in backup_folders() for index, backup in enumerate(backups)
            if (index >= BACKUP_KEEP or datetime.strptime(backup.name[:15], "%Y%m%d-%H%M%S") < oldest)
            and delete_backup(backup)]


def backup_file(path, now=None):
    """Copy path to BACKUP_ROOT/<parent>--<name>-<hash of its full path>/<time>-<name>, record the full path in
    origin.txt beside it, then prune every file's backups. Returns the backup and the deleted paths.

    An identical previous backup is replaced, so the kept backups are different versions."""
    path, now = Path(os.path.abspath(path)), now or datetime.now()
    key = hashlib.sha256(os.path.normcase(path).encode("utf-8")).hexdigest()[:8]
    folder = BACKUP_ROOT / f"{path.parent.name}--{path.name}-{key}"
    BACKUP_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)   # a config file can hold secrets
    folder.mkdir(exist_ok=True)
    # Copy under a name that no prune sees, then link it: a link never overwrites another agent's backup.
    fd, temporary = tempfile.mkstemp(dir=folder, prefix=".tmp-")
    os.close(fd)
    try:
        shutil.copy2(path, temporary)
        while True:
            backup = folder / (now.strftime("%Y%m%d-%H%M%S-%f-") + path.name)
            try:
                os.link(temporary, backup)
                break
            except FileExistsError:
                now += timedelta(microseconds=1)
    finally:
        os.unlink(temporary)
    (folder / "origin.txt").write_text(f"{path}\n", encoding="utf-8")
    replaced = []
    previous = max((b for b in folder.glob("[0-9]*-*") if b.name < backup.name), default=None)
    try:
        if previous and filecmp.cmp(previous, backup, shallow=False) and delete_backup(previous):
            replaced.append(previous)
    except FileNotFoundError:
        pass   # another agent replaced or pruned it
    return backup, replaced + prune_backups(now)
