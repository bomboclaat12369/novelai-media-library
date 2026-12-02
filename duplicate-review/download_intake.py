"""Read-only reconciliation of historical gallery-dl archives and collection folders."""
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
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
IMAGEPOND_NAME = re.compile(r"([A-Za-z0-9_-]+)_([A-Za-z0-9]{8})$")
IMAGEPOND_FOLDER = re.compile(r"(?:^|[\s_-])imagepond(?:$|[\s_-])", re.I)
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


def listed_names(report_path):
    by_post = defaultdict(set)
    if report_path and report_path.is_file():
        with closing(sqlite3.connect(report_path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='historical_names'").fetchone():
                for post, name, key in db.execute("SELECT post,name,id FROM historical_names"):
                    by_post[post, name.casefold()].add(key)
    return by_post


def distinctive(stem):
    # Camera counters and common titles can repeat within a single post.
    return bool(re.fullmatch(r"\d{13,20}|[0-9a-fA-F]{16,}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", stem)
                or re.fullmatch(r"[A-Za-z0-9_-]{10,}", stem) and len(set(stem)) >= 8
                and re.search(r"[a-z]", stem) and re.search(r"[A-Z].*[A-Z]", stem)
                and re.search(r"\d.*[a-zA-Z]", stem))


def pond_slug(path):
    match = IMAGEPOND_NAME.fullmatch(path.stem)
    if match and any(IMAGEPOND_FOLDER.search(part) for part in path.parent.parts):
        return "imagepond" + re.sub("[-_]+", "-", match[1].lower()).strip("-"), match[1]
    return None, ""


def host_candidates(path, archive_keys, listed, competing, filename_keys):
    slug, title = pond_slug(path)
    host_keys = {key for key in listed if key in archive_keys}
    if len(filename_keys) == 1 and host_keys == {filename_keys[0][0]} and slug not in archive_keys:
        return (), False, ""
    if not host_keys and slug not in archive_keys:
        return (), False, ""
    claimed = host_keys | {key for key, _ in filename_keys}
    if slug in archive_keys:
        claimed.add(slug)
    if len(listed) == 1 and host_keys:
        key = next(iter(host_keys))
        pond_name = key.startswith("imagepond") and IMAGEPOND_NAME.fullmatch(path.stem)
        strong = key.startswith(("pixhost","imagepond")) and (distinctive(path.stem) or bool(pond_name))
        evidence = "Source post and filename"
    else:
        # The host truncates long filenames. Only use an exact, distinctive
        # title below the observed truncation length and without a competing ID.
        strong = not listed and slug not in competing and len(title) < 50 and distinctive(title)
        evidence = "ImagePond filename" if slug in archive_keys else "Source filename"
    return claimed, len(claimed) == 1 and strong, evidence


def same_upload(possible):
    if len(possible) == 1:
        return True
    if len({(Path(c["path"]).name.casefold(), c["bytes"]) for _, c in possible}) != 1:
        return False
    # A repeated filename can even have the same length and different contents.
    digests = set()
    for _, copy in possible:
        with open(copy["path"], "rb") as handle:
            digests.add(hashlib.file_digest(handle, "sha256").digest())
        if len(digests) > 1:
            return False
    return True


def archive_preview(roots, archive_paths, report_path=None):
    if not roots or not archive_paths:
        raise ValueError("Choose a collection and at least one archive.")
    archive_keys = set()
    for archive in archive_paths:
        archive_keys.update(read_archive(archive))
    matches = defaultdict(list)
    candidates = defaultdict(list)
    enumerated_names = set()
    names = listed_names(report_path)
    # ImagePond sometimes disambiguates a repeated title in the page URL.
    # A title without that suffix cannot distinguish the two uploads.
    competing = {key.rsplit("-", 1)[0] for key in archive_keys if key.startswith("imagepond") and "-" in key}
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
                    if source["kind"] == "forum":
                        numbered = re.fullmatch(r"(.+)\.\d+", path.stem)
                        if numbered:
                            enumerated_names.add((source["post_id"], (numbered[1]+path.suffix).casefold()))
                        listed = names.get((source["post_id"], name.casefold()), ())
                        claimed, strong, evidence = host_candidates(path, archive_keys, listed, competing, keys)
                        if claimed:
                            size = path.stat().st_size
                            for k in claimed:
                                candidates[k].append((strong, {"path":str(path), "post":source["post_id"],
                                    "position":None, "bytes":size,
                                    "quarantined":source["quarantine"], "evidence":evidence}))
                            continue
                    if len(keys) > 1:
                        ambiguous.update(key for key, _ in keys)
                        for key,position in keys:
                            candidates[key].append((False,dict(path=str(path),post=source["post_id"],position=position,
                                bytes=path.stat().st_size,quarantined=source["quarantine"],evidence="Ambiguous host ID")))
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
        possible = candidates.get(key, [])
        if possible:
            # Different CDN filenames for one title (or different lengths for the
            # same filename) cannot identify an upload from the title alone.
            try:
                consistent = any(strong for strong, _ in possible) and same_upload(possible)
            except OSError as error:
                skip_error(error)
                consistent = False
            for strong, copy in possible:
                name = Path(copy["path"]).name.casefold()
                if strong and consistent and (copy["post"], name) not in enumerated_names:
                    copies.append(copy)
                    seen_keys.add(Path(copy["path"]))
        if any(c["bytes"] and not c["quarantined"] for c in copies):
            status = "located"
        elif any(c["quarantined"] for c in copies):
            status = "quarantined"
        elif copies:
            status = "check_file"
        elif key in ambiguous or possible:
            status = "ambiguous"
        elif key.startswith(("goonbox", "pixeldrain", "instagram", "socialmediagirlsforum")):
            status = "unlocated"
        else:
            status = "unmapped"
        counts[status] += 1
        row = {"key": key, "status": status, "copies": copies}
        if possible and not copies:
            row["candidates"] = [copy for _, copy in possible]
        rows.append(row)
    return {"counts": dict(counts), "rows": rows, "files": len(seen_paths), "matched_files": len(seen_keys),
            "archive_entries": len(archive_keys), "partial_streams": partials, "issues": issues}
