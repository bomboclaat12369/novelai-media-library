"""Build a portable wardrobe from the exact native PNGs in a reviewed catalog."""

import argparse
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo


def check_fit(project, subject, angle, view):
    decision = view.get("outfitApproval")
    if not decision:
        raise ValueError("Missing locked outfit review for " + view["file"])
    verified = subprocess.run(
        ["node", "tools/suite-review/outfit.cjs", "release", decision],
        cwd=project, capture_output=True, text=True, encoding="utf-8", timeout=120)
    if verified.returncode:
        raise ValueError("Outfit on hold. " + verified.stderr[:350])
    if json.loads(verified.stdout) != dict(subject=subject, view=angle, sha256=view["sha256"]):
        raise ValueError("Review does not match this character, angle and artwork")


def build(approval_path, destination):
    raw = approval_path.read_bytes()
    catalog = json.loads(raw)
    project = Path(__file__).resolve().parents[1]
    history = project / ".suite-private/art/locks/legacy.json"
    legacy = json.loads(history.read_bytes())["catalogs"] if history.is_file() else []
    archived = hashlib.sha256(raw).hexdigest() in legacy
    root = approval_path.resolve().parent
    if destination.suffix.lower() != ".zip":
        raise ValueError("The output must be a ZIP file.")
    width, height = catalog["canvas"]["width"], catalog["canvas"]["height"]
    expected_header = b"\x89PNG\r\n\x1a\n"
    assets = {}
    outfits = []
    ids = set()
    for index, outfit in enumerate(catalog["outfits"], 1):
        outfit_id = outfit["id"]
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", outfit_id) or outfit_id in ids:
            raise ValueError(f"Invalid or duplicate outfit ID: {outfit_id}")
        ids.add(outfit_id)
        if not outfit["views"]:
            raise ValueError(f"No selected views for {outfit_id}")
        views = {}
        for angle, view in outfit["views"].items():
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", angle):
                raise ValueError(f"Invalid view name for {outfit_id}: {angle}")
            source = (root / view["file"]).resolve()
            if not source.is_relative_to(root):
                raise ValueError(f"Art outside the catalog directory: {source}")
            if not archived:
                check_fit(project, catalog["character"]["name"].lower(), angle, view)
            arcname = f"art/{outfit_id}/{angle}.png"
            assets[arcname] = (source, view["sha256"])
            views[angle] = {**{k:v for k,v in view.items() if k!="outfitApproval"}, "file": arcname}
        total = len(catalog["outfits"])
        print(f"[{'#' * (20 * index // total):<20}] {index}/{total} outfits checked", flush=True)
        photo_ids = [p["libraryPhotoId"] for p in outfit["sourcePhotos"] if p.get("libraryPhotoId")]
        outfits.append(dict(id=outfit_id, name=outfit["name"], views=views, matchingSourcePhotoIds=photo_ids))

    package = {k: catalog[k] for k in ("schemaVersion", "character", "canvas", "approval")}
    package["outfits"] = outfits
    approved = date.fromisoformat(catalog["approval"]["date"])
    stamp = (approved.year, approved.month, approved.day, 0, 0, 0)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with ZipFile(temporary, "w") as archive:
            archive.writestr(ZipInfo("wardrobe.json", stamp), json.dumps(package, ensure_ascii=False, indent=2) + "\n")
            for name, (source, expected_digest) in assets.items():
                data = source.read_bytes()
                if hashlib.sha256(data).hexdigest() != expected_digest:
                    raise ValueError(f"Artwork differs from the approved file: {source.name}")
                if (data[:8] != expected_header or data[12:16] != b"IHDR"
                        or struct.unpack(">II", data[16:24]) != (width, height) or data[25] != 6):
                    raise ValueError(f"Expected a {width} by {height} RGBA PNG: {source.name}")
                archive.writestr(ZipInfo(name, stamp), data)
        with ZipFile(temporary) as archive:
            if json.loads(archive.read("wardrobe.json")) != package:
                raise ValueError("The archive index failed verification.")
            for name, (_, expected_digest) in assets.items():
                with archive.open(name) as member:
                    if hashlib.file_digest(member, "sha256").hexdigest() != expected_digest:
                        raise ValueError(f"Archive verification failed for {name}")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return len(outfits), len(assets)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    outfits, views = build(args.catalog, args.output)
    print(f"Verified {outfits} outfits and {views} views in {args.output}")
