import glob
import re
from datetime import datetime, timedelta
from pathlib import Path

BACKUP_KEEP, BACKUP_DAYS = 3, 7


def prune_backups(path, now=None):
    """Keep the BACKUP_KEEP newest `<file>.bak-*` beside path and delete any older than BACKUP_DAYS.

    A backup's age comes from the yyyymmdd[-HHMMSS] at the start of its suffix, else from its mtime.
    Returns the deleted paths."""
    path, now = Path(path), now or datetime.now()

    def stamp(backup):
        match = re.match(r"(\d{8})(?:-(\d{6}))?", backup.name[len(path.name) + len(".bak-"):])
        if match:
            try:
                return datetime.strptime(match[1] + (match[2] or "000000"), "%Y%m%d%H%M%S")
            except ValueError:
                pass
        return datetime.fromtimestamp(backup.stat().st_mtime)

    backups = sorted(((stamp(b), b.name, b) for b in path.parent.glob(glob.escape(path.name) + ".bak-*") if b.is_file()),
                     reverse=True)
    deleted = []
    for index, (when, _, backup) in enumerate(backups):
        if index >= BACKUP_KEEP or now - when > timedelta(days=BACKUP_DAYS):
            backup.unlink()
            deleted.append(backup)
    return deleted
