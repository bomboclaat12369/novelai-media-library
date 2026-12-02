"""Single-post pilot using the user's existing gallery-dl environment and a private Workbench intake."""
import argparse
import errno
from datetime import date
from functools import lru_cache
import json
from pathlib import Path
import re
import shutil
import subprocess
import sqlite3
import sys
import uuid
from urllib.parse import urlsplit, urlunsplit

from download_queue import DownloadQueue, single_worker


FORUM_POST = re.compile(r"https://forums\.socialmediagirls\.com/posts/(\d+)/?")
FORUM_THREAD = re.compile(r"https://forums\.socialmediagirls\.com/threads/[a-zA-Z0-9_.-]+\.\d+/?")
HOST_CATEGORIES = {"socialmediagirlsforum", "goonbox", "imagepond", "bunkr", "pixhost", "imgbb", "pixeldrain"}


class SourceTransferError(ValueError):
    """Safe for display. Excludes signed URLs, cookies, and response bodies."""


class ReviewStreams(ValueError):
    queue_status = "review_streams"


def stop_on_storage_error(error):
    if isinstance(error, sqlite3.Error) or isinstance(error, OSError) and error.errno == errno.ENOSPC:
        raise error


def public_source(url):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.hostname or "", parts.path, "", ""))


def validate_media(path):
    images = {"jpeg_pipe":".jpg", "png_pipe":".png", "webp_pipe":".webp", "gif":".gif", "apng":".png",
              "bmp_pipe":".bmp", "tiff_pipe":".tif", "avif":".avif"}
    formats = ",".join([*images, "image2", "mov", "matroska", "webm", "avi", "mpegts", "asf"])
    flags = ["-v", "error", "-protocol_whitelist", "file,pipe", "-format_whitelist", formats]
    probe = subprocess.run(["ffprobe", *flags, "-show_entries", "stream=codec_type,codec_name:format=format_name:format_tags=major_brand",
                            "-of", "json", str(path)], capture_output=True, check=True, timeout=60)
    info = json.loads(probe.stdout)
    types = {s["codec_type"] for s in info["streams"]}
    if "video" not in types:
        raise ValueError("Media has no image or video stream.")
    fmt = info["format"]["format_name"]
    ext = images.get(fmt)
    if fmt == "image2":
        ext = {"mjpeg":".jpg", "png":".png", "webp":".webp", "bmp":".bmp", "tiff":".tif"}.get(info["streams"][0]["codec_name"])
    if info["format"].get("tags", {}).get("major_brand") in ("avif", "avis"):
        ext = ".avif"
    is_image = ext is not None
    if not is_image and "audio" not in types:
        raise ReviewStreams("Video has no audio stream. Review whether this source is intentionally silent.")
    subprocess.run(["ffmpeg", *flags, "-xerror", "-i", str(path), "-frames:v", "1", "-f", "null", "-"],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=90)
    if is_image:
        return ext
    return {"mov":".mp4", "matroska":".mkv", "avi":".avi", "asf":".wmv", "mpegts":".ts"}[fmt.split(",")[0]]


@lru_cache(maxsize=1)
def configure_gallery_logging():
    import logging
    from gallery_dl import output
    output.initialize_logging(logging.CRITICAL)


def run_post(queue, url, archived, cookies, max_items=50, *, thread=None, should_pause=None, list_only=False):
    configure_gallery_logging()
    from gallery_dl import config, extractor, formatter, job
    from gallery_dl.extractor.common import Message
    config.set(("cache",), "file", ":memory:")
    config.set(("output",), "mode", "null")
    # The forum login belongs only to the forum extractor. Linked hosts use their own sessions.
    config.set(("extractor", "socialmediagirlsforum"), "cookies", str(cookies))
    config.set(("extractor",), "cookies-update", False)
    config.set(("extractor",), "retries", 1)
    config.set(("extractor",), "timeout", 15)
    config.set(("extractor",), "directory", [])
    config.set(("extractor",), "filename", "media.{extension}")
    config.set(("extractor",), "async", False)
    entry_url = thread or url
    if FORUM_THREAD.fullmatch(url):
        # Explicit page one prevents a latest-first traversal to a different page.
        config.set(("extractor", "socialmediagirlsforum"), "order-posts", "asc")
        page = extractor.find(url.rstrip("/") + "/page-1")
        first = next((meta["post"]["id"] for kind, _, meta in page if kind == Message.Directory and meta.get("post")), None)
        if not first:
            raise ValueError("No accessible post was found on the first page.")
        url = f"https://forums.socialmediagirls.com/posts/{first}/"
    match = FORUM_POST.fullmatch(url)
    if not match:
        raise ValueError("Use a SocialMediaGirls post or thread link.")
    post_id = match[1]
    outcomes = []
    capped = False
    paused = False
    def walk(extr, source_url, context, ancestors):
        nonlocal capped, paused
        child_index = 0
        extractor_logger = extr.log
        for kind, target, meta in extr:
            if paused or (should_pause and should_pause()):
                paused = True
                return
            if kind == Message.Directory:
                continue
            child_index += 1
            if max_items is not None and len(outcomes) >= max_items:
                capped = True
                return
            if extr.category == "socialmediagirlsforum":
                post = meta.get("post") or {}
                if str(post.get("id")) != post_id or not meta.get("num"):
                    raise ValueError("The extractor did not establish the requested post and position.")
                when = post.get("date")
                if isinstance(when, date):
                    when = when.strftime("%Y-%m-%d")
                position, child, when = int(meta["num"]), (), when
            else:
                position, child, when = context
            if kind == Message.Queue:
                safe = public_source(target)
                sub = extractor.find(target) if urlsplit(target).scheme == "https" else None
                if not sub or sub.category not in HOST_CATEGORIES - {"socialmediagirlsforum"} or safe in ancestors or len(ancestors) >= 6:
                    outcomes.append({"status":"unsupported", "source":safe, "position":position})
                    continue
                subchild = child + ((child_index,) if context is not None else ())
                try:
                    walk(sub, safe, (position, subchild, when), ancestors | {safe})
                except Exception as error:
                    stop_on_storage_error(error)
                    outcomes.append({"status":"failed", "source":safe, "position":position, "error":type(error).__name__})
            elif kind == Message.Url:
                if urlsplit(target).scheme not in ("http", "https"):
                    outcomes.append({"status":"unsupported", "source":source_url, "position":position})
                    continue
                metadata = {**meta, "category":extr.category, "subcategory":extr.subcategory}
                key = extr.category + formatter.parse(extr.archive_fmt).format_map(metadata)
                subpos = child + ((child_index,) if context is not None else ())
                name = ".".join(str(metadata.get(k) or "") for k in ("filename","extension"))
                if list_only:
                    outcomes.append({"key":key,"position":position,"child":subpos,"name":name,"date":when})
                    continue
                queue.observe(key, post_url=url, post_id=post_id, post_date=when, position=position,
                              child=json.dumps(subpos), source_url=source_url, initial=archived.get(key, "queued"),
                              original_name=name,
                              entry_url=entry_url)
                def transfer(scratch):
                    config.set(("extractor",), "base-directory", str(scratch))
                    extr.log = extractor_logger
                    download = job.DownloadJob(extr)
                    download.handle_directory(dict(metadata))
                    responses = []
                    def observe_response(response, *args, **kwargs):
                        responses.append(response.status_code)
                    hooks = extr.session.hooks.setdefault("response", [])
                    hooks.append(observe_response)
                    try:
                        download.handle_url(target, dict(metadata))
                    finally:
                        hooks.remove(observe_response)
                    if download.status:
                        status = f"HTTP {responses[-1]}" if responses else "transfer did not complete"
                        raise SourceTransferError(f"Media host: {status}")
                    return Path(download.pathfmt.realpath)
                try:
                    before = queue.stored(key)
                    status = queue.receive(key, transfer, validate_media) if before in ("queued", "failed") else before
                    outcomes.append({"key":key, "position":position, "child":subpos, "status":"reused" if before=="complete" else status})
                except Exception as error:
                    stop_on_storage_error(error)
                    if isinstance(error, ReviewStreams):
                        outcomes.append({"key":key, "position":position, "child":subpos, "status":"review_streams"})
                        continue
                    reason = str(error) if isinstance(error, SourceTransferError) or type(error) is ValueError and str(error) in {
                        "The extractor could not finish this download.", "Transfer produced no staged media file.",
                        "Transfer produced an empty file.", "Media has no image or video stream.",
                        "Video has no audio stream. Review whether this source is intentionally silent.",
                        "Existing stored file failed its checksum."
                    } else type(error).__name__
                    outcomes.append({"key":key, "position":position, "status":"failed", "error":reason})
    try:
        walk(extractor.find(url), url, None, {url})
    except Exception as error:
        stop_on_storage_error(error)
        outcomes.append({"status":"failed", "source":url, "error":type(error).__name__})
    if capped:
        outcomes.append({"status":"limited"})
    if paused:
        outcomes.append({"status":"paused"})
    if not list_only:
        queue.record_attempt(url, outcomes)
    return outcomes


if __name__ == "__main__":
    from download_intake import read_archive
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--collection")
    parser.add_argument("--thread-token", type=lambda value: uuid.UUID(value).hex)
    parser.add_argument("--archive", type=Path, action="append", default=[])
    parser.add_argument("--preview-stdin", action="store_true")
    parser.add_argument("--cookies", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("post")
    args = parser.parse_args()
    if not 1 <= args.limit <= 100 or not all(shutil.which(x) for x in ("ffprobe", "ffmpeg")):
        parser.error("Choose 1–100 items and install FFmpeg and ffprobe before the transfer pilot.")
    if args.preview_stdin:
        keys = json.load(sys.stdin)
    elif args.archive:
        keys = {key: "archive_review" for path in args.archive for key in read_archive(path)}
    else:
        parser.error("Preview or supply the historical archives first.")
    with single_worker(args.state):
        queue = DownloadQueue(args.state, args.collection)
        if args.thread_token:
            from download_thread import ThreadIndex, fetch_page
            configure_gallery_logging()
            marker = args.state / ("pause-" + args.thread_token)
            index = ThreadIndex(queue, args.post)
            phase = index.download(args.thread_token,
                lambda url, page: fetch_page(url, page, args.cookies),
                lambda post: run_post(queue, f"https://forums.socialmediagirls.com/posts/{post}/", keys,
                                      args.cookies, None, thread=index.url, should_pause=marker.exists),
                marker.exists)
            marker.unlink(missing_ok=True)
            if phase == "source_error":
                raise SystemExit(1)
        else:
            print(json.dumps(run_post(queue, args.post, keys, args.cookies, args.limit)))
