"""Read-only reconciliation of historical gallery-dl archives and collection folders."""
from collections import Counter, defaultdict
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3

from bulk.sources import QUARANTINE, source_of


MEDIA = frozenset(".jpg .jpeg .jpe .jfif .png .webp .gif .bmp .avif .tif .tiff .mp4 .mov .mkv .m4v .webm .avi .wmv .ts".split())
PAREN_HOST_ID = re.compile(r"\(([A-Za-z0-9]+)\)$")
INSTAGRAM = re.compile(r"(\d{10,})_(\d+)$")
FORUM = re.compile(r"(\d+)_(\d+)(?:_(\d+))?_(.+)$")
STREAM_PART = re.compile(r"(?:^|[._-])fdash[-_]", re.I)
STATUS = ("located", "quarantined", "check_file", "ambiguous", "unlocated", "unmapped")


def read_archive(path):
    path = Path(path).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}:
        raise ValueError("Choose a gallery-dl SQLite archive.")
    # An immutable reader never creates a WAL or SHM next to the original.
    # A live journal could contain newer rows, so defer that archive.
    for suffix in ("-wal", "-journal"):
        sidecar = Path(str(path) + suffix)
        if sidecar.exists() and sidecar.stat().st_size:
            raise ValueError("Finish the active download and close the archive before previewing it.")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='archive'").fetchone():
            raise ValueError("This file has no gallery-dl archive table.")
        return {key for key, in db.execute("SELECT entry FROM archive") if isinstance(key, str) and key}


def historical_keys(path, source):
    """Only formats backed by the historical extractor and its filename template."""
    stem = path.stem
    if source["kind"] == "forum":
        match = PAREN_HOST_ID.search(stem)
        if match:
            yield "goonbox" + match[1], None
            yield "pixeldrain" + match[1], None
        match = FORUM.fullmatch(stem)
        if match and match[1] == source["post_id"]:
            for kind in ("i", "v"):
                yield f"socialmediagirlsforum{match[1]}/{kind}{match[3] or '0'}_{match[4]}", int(match[2])
    elif source["kind"] == "instagram":
        match = INSTAGRAM.fullmatch(stem)
        if match:
            yield "instagram" + match[1], int(match[2])


def is_link(path):
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400)


def archive_preview(roots, archive_paths):
    if not roots or not archive_paths:
        raise ValueError("Choose a collection and at least one archive.")
    archive_keys = set()
    for archive in archive_paths:
        archive_keys.update(read_archive(archive))
    matches = defaultdict(list)
    ambiguous = set()
    seen_paths = set()
    seen_keys = set()
    issues = []
    partials = 0
    def skip_error(error):
        issues.append(str(error))
    for root in dict.fromkeys(roots):
        root = Path(root)
        if not root.is_dir() or is_link(root):
            issues.append(f"Folder unavailable or linked: {root}")
            continue
        for base, directories, files in os.walk(root, onerror=skip_error):
            try:
                directories[:] = [d for d in directories if not is_link(Path(base, d))]
            except OSError as error:
                skip_error(error)
                directories.clear()
            for name in files:
                path = Path(base, name)
                if path in seen_paths:
                    continue
                if path.suffix.lower() not in MEDIA:
                    continue
                seen_paths.add(path)
                if STREAM_PART.search(name):
                    partials += 1
                    continue
                try:
                    if is_link(path):
                        continue
                    source = source_of(str(path))
                    keys = [(key, pos) for key, pos in historical_keys(path, source) if key in archive_keys]
                    if len(keys) > 1:
                        ambiguous.update(key for key, _ in keys)
                    if len(keys) != 1:
                        continue
                    key, position = keys[0]
                    size = path.stat().st_size
                    matches[key].append({"path": str(path), "post": source["post_id"],
                                         "position": position, "bytes": size, "quarantined": source["quarantine"]})
                    seen_keys.add(path)
                except OSError as error:
                    skip_error(error)
    counts = Counter(dict.fromkeys(STATUS, 0))
    rows = []
    for key in sorted(archive_keys):
        copies = matches.get(key, [])
        if any(c["bytes"] and not c["quarantined"] for c in copies):
            status = "located"
        elif any(c["quarantined"] for c in copies):
            status = "quarantined"
        elif copies:
            status = "check_file"
        elif key in ambiguous:
            status = "ambiguous"
        elif key.startswith(("goonbox", "pixeldrain", "instagram", "socialmediagirlsforum")):
            status = "unlocated"
        else:
            status = "unmapped"
        counts[status] += 1
        rows.append({"key": key, "status": status, "copies": copies})
    return {"counts": dict(counts), "rows": rows, "files": len(seen_paths), "matched_files": len(seen_keys),
            "archive_entries": len(archive_keys), "partial_streams": partials, "issues": issues}
