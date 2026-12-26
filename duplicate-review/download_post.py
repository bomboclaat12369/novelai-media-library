"""Single-post pilot using the user's existing gallery-dl environment and a private Workbench intake."""
import argparse
from contextlib import ExitStack, closing
import errno
from datetime import date
from functools import lru_cache
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sqlite3
import sys
import uuid
from urllib.parse import urljoin, urlsplit, urlunsplit

import tracking
from download_queue import DownloadQueue, PreparedVideo, WorkerBusy, single_worker
from imagepond_pacing import ImagePondPacing, WaitStopped, imagepond
from archive_post_images import PostImages, forum_link_target, imagepond_key
from download_failures import failure_fields
from thread_images import photo_filename


FORUM_POST = re.compile(r"https://forums\.socialmediagirls\.com/posts/(\d+)/?")
FORUM_THREAD = re.compile(r"https://forums\.socialmediagirls\.com/threads/[a-zA-Z0-9_.-]+\.\d+/?")
HOST_CATEGORIES = {"socialmediagirlsforum", "goonbox", "imagepond", "bunkr", "pixhost", "imgbb", "pixeldrain"}


class SourceTransferError(ValueError):
    """Safe for display. Excludes signed URLs, cookies, and response bodies."""


NO_AUDIO = "No audio track or matching audio file was found."
SEPARATE_AUDIO = "A separate stream needs inspection."
INCOMPLETE_VIDEO = "Video saved for inspection. The source did not confirm the transfer completed."
_PART = re.compile(r'(.+?)([._-]fdash[-_])[\w-]+\.(?:m4a|aac|mp4|webm|opus|ogg)(\.part)?',re.I)


def stream_parts(path):
    """Exact-base evidence only. A match here is not permission to merge."""
    part = _PART.fullmatch(path.name)
    stem = (part[1] if part else path.stem).casefold()
    return [p for p in path.parent.iterdir() if p != path and
            (p.name.casefold()==path.name.casefold()+'.part' or
             (match := _PART.fullmatch(p.name)) and match[1].casefold()==stem)]


def staged_media(expected):
    if expected.is_file():
        return expected
    parts = stream_parts(expected)
    videos = [part for part in parts if re.search(r'v\.(?:mp4|webm)$',part.name,re.I)]
    return videos[0] if len(videos)==1 else expected


def stop_on_storage_error(error):
    if isinstance(error, sqlite3.Error) or isinstance(error, OSError) and error.errno == errno.ENOSPC:
        raise error


def public_source(url):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.hostname or "", parts.path, "", ""))


LINKED_MEDIA_PATHS = {
    "turbo.cr": ("turbo", r"/(?:v|d|embed|a)/[\w-]+/?"),
    "gofile.io": ("gofile", r"/d/[\w-]+/?"),
    "erome.com": ("erome", r"/a/[\w-]+/?"),
    "cyberdrop.cr": ("cyberdrop", r"/[efa]/[\w-]+/?"),
}


def linked_media_category(url):
    parsed = urlsplit(url)
    entry = LINKED_MEDIA_PATHS.get((parsed.hostname or "").removeprefix("www."))
    if entry and parsed.scheme == "https" and re.fullmatch(entry[1], parsed.path, re.ASCII):
        return entry[0]
    return None


IMAGEPOND_PLAYER = re.compile(r"https://(?:www\.)?imagepond\.net/videos/([A-Za-z0-9_-]+)/?")
LINKED_CATEGORIES = {category for category, _ in LINKED_MEDIA_PATHS.values()}


class VideoPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.video = self.in_title = False
        self.title = ""
        self.sources = set()

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
        if tag == "video":
            self.video = True
        if self.video and tag in ("video", "source"):
            value = dict(attrs).get("src")
            if value:
                self.sources.add(value)

    def handle_data(self, data):
        if self.in_title:
            self.title += data

    def handle_endtag(self, tag):
        if tag == "video":
            self.video = False
        elif tag == "title":
            self.in_title = False


def player_items(host, target, identifier):
    from gallery_dl.extractor.common import Message
    response = host.request(target)
    final = IMAGEPOND_PLAYER.fullmatch(response.url)
    if not final or final[1] != identifier:
        raise SourceTransferError("The ImagePond video link opened a different page.")
    page = VideoPage()
    page.feed(response.text)
    originals = set()
    for src in page.sources:
        media = urljoin(response.url, src)
        parts = urlsplit(media)
        if parts.scheme == "https" and parts.netloc == "media.imagepond.net" and parts.path.lower().endswith(".mp4"):
            originals.add(media)
    if len(originals) != 1:
        raise SourceTransferError("The ImagePond player did not identify one original MP4.")
    media, = originals
    name = Path(page.title.strip()).name
    if not name.lower().endswith(".mp4"):
        name = Path(urlsplit(media).path).name
    meta = {"id":"videos/"+identifier, "filename":name[:-4], "extension":"mp4",
            "_http_headers":{"Referer":target}}
    yield Message.Directory, "", meta
    yield Message.Url, media, meta


def imagepond_original_key(url):
    # These literal file paths map directly to gallery-dl's domain/path/filename archive format.
    match = re.fullmatch(r"https://media\.imagepond\.net/(media/(?:images/)?[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?i:jpe?g|png|gif|webp|avif))", url)
    if not match:
        return None
    stem, extension = match[1].rsplit(".", 1)
    return f"directlinkmedia.imagepond.net/{stem}.{extension.lower()}"


def can_check_locally(db, key, archives):
    if key in archives:
        return True
    row = db.execute("SELECT status FROM media WHERE media_key=?",(key,)).fetchone()
    return bool(row and row[0] in ("complete","recovery","review_streams","quarantined"))


def local_file_link(queue, db, post, link, archives, thread, *, redirect=None, child_prefix=()):
    """Resolve an individual provider file from the archive or a recorded source identity."""
    target = link["target"]
    if link["direct"]:
        # Older checkpoints stored the exact gallery-dl key only for recognized photos.
        key = link.get("media_key") or link.get("image_key")
        if not key or not key.startswith("socialmediagirlsforum") or not can_check_locally(db,key,archives):
            return None
        meta = link["meta"]
        post_url = f"https://forums.socialmediagirls.com/posts/{post}/"
        name = ".".join(str(meta.get(k) or "") for k in ("filename","extension"))
        queue.observe_in(db,key,post_url=post_url,post_id=post,post_date=meta["post"].get("date"),
                         position=link["position"],child="[]",source_url=public_source(target),
                         initial=archives.get(key,"queued"),original_name=name,entry_url=thread)
        status = queue.stored_in(db,key)
        if status in ("queued","failed"):
            return None
        return {"status":"reused" if status=="complete" else status,"key":key,"position":link["position"],"child":[],
                "local_match":"Matched recorded forum file ID locally"}
    pond = re.fullmatch(r"https://(?:www\.)?imagepond\.net/(?:i|img|image|video)/([A-Za-z0-9_.~-]+)/?",target)
    pix = re.fullmatch(r"https://(?:www\.)?pixhost\.(?:cc|to|org)/show/\d+/(\d+)_[^/?#]+",target)
    original = imagepond_original_key(target)
    if pond:
        provider, direct_key = "imagepond", imagepond_key(target)
    elif pix:
        provider, direct_key = "pixhost", "pixhost" + pix[1]
    elif player := IMAGEPOND_PLAYER.fullmatch(target):
        provider, direct_key = "imagepondvideos/", "imagepondvideos/" + player[1]
    elif original:
        provider, direct_key = "directlinkmedia.imagepond.net/", original
    else:
        return None
    prior = db.execute("""SELECT DISTINCT media_key FROM occurrences WHERE source_url=? LIMIT 2""",(target,)).fetchall()
    if len(prior)>1:
        return None
    key = prior[0][0] if prior else direct_key
    if redirect:
        canonical = imagepond_key(redirect[0])
        if not pond or not canonical or canonical not in archives or (prior and key != canonical):
            return None
        key = canonical
    if not key or not key.startswith(provider) or (key!=direct_key and direct_key in archives):
        return None
    if not can_check_locally(db,key,archives):
        return None
    # File availability and user decisions are independent of the URL match.
    name = link.get("original_name")
    if not name and prior:
        found = db.execute("""SELECT s.original_name FROM occurrences o JOIN source_details s
            USING(post_url,link_position,child_position,media_key) WHERE o.source_url=? AND o.media_key=?
            AND s.original_name IS NOT NULL LIMIT 1""",(target,key)).fetchone()
        name = found[0] if found else None
    pos = link["position"]
    child = [*child_prefix,1]
    post_url = f"https://forums.socialmediagirls.com/posts/{post}/"
    queue.observe_in(db,key,post_url=post_url,post_id=post,post_date=link["meta"]["post"].get("date"),
                     position=pos,child=json.dumps(child),source_url=target,initial=archives.get(key,"queued"),
                     original_name=name,entry_url=thread)
    status = queue.stored_in(db,key)
    if status in ("failed","queued"):
        return None
    outcome = {"status":"reused" if status=="complete" else status,"key":key,"position":pos,"child":child}
    if redirect:
        tracking.journal().observe(db,"download.provider_redirect",target,
            {"source":target,"destination":redirect[0],"http_status":redirect[1],"media_key":key})
        outcome.update(redirect_url=redirect[0],redirect_match="Permanent redirect matched archive ID")
    else:
        outcome["local_match"] = "Matched recorded file URL locally" if prior else "Matched archive ID locally"
        if thread and child_prefix:
            db.execute("INSERT OR IGNORE INTO album_archive_matches VALUES(?,?,?,?,?,?)",
                       (thread,post,pos,json.dumps(child),key,target))
    return outcome


class ArchivedRedirect(Exception):
    def __init__(self, outcome):
        self.outcome = outcome


def validate_media(path, *, check_parts=True, transfer_failed=False):
    images = {"jpeg_pipe":".jpg", "png_pipe":".png", "webp_pipe":".webp", "gif":".gif", "apng":".png",
              "bmp_pipe":".bmp", "tiff_pipe":".tif", "avif":".avif"}
    formats = ",".join([*images, "image2", "mov", "matroska", "webm", "avi", "mpegts", "asf"])
    flags = ["-v", "error", "-protocol_whitelist", "file,pipe", "-format_whitelist", formats]
    probe = subprocess.run(["ffprobe", *flags, "-show_entries", "stream=codec_type,codec_name:format=format_name,duration:format_tags=major_brand",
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
    subprocess.run(["ffmpeg", *flags, "-xerror", "-i", str(path), "-frames:v", "1", "-f", "null", "-"],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=90)
    if is_image:
        return ext
    ext = {"mov":".mp4", "matroska":".mkv", "avi":".avi", "asf":".wmv", "mpegts":".ts"}[fmt.split(",")[0]]
    if transfer_failed:
        # Decoding one frame cannot prove a failed transfer delivered a whole video.
        return PreparedVideo(path,ext,INCOMPLETE_VIDEO)
    parts = stream_parts(path) if check_parts else []
    if any(part.suffix.lower()=='.part' for part in parts):
        return PreparedVideo(path,ext,SEPARATE_AUDIO)
    for source in (path,*parts):
        component = _PART.fullmatch(source.name)
        if component and (component[2].lower()!='.fdash-' or component[3]):
            return PreparedVideo(path,ext,SEPARATE_AUDIO)
    if _PART.fullmatch(path.name) and not parts:
        return PreparedVideo(path,ext,SEPARATE_AUDIO)
    if "audio" in types:
        return ext
    if not parts:
        return PreparedVideo(path,ext,NO_AUDIO)
    if len(parts)!=1:
        return PreparedVideo(path,ext,SEPARATE_AUDIO)
    audio,=parts
    if not audio.is_file() or audio.resolve()!=audio:
        return PreparedVideo(path,ext,SEPARATE_AUDIO)
    probe = subprocess.run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-format_whitelist",
                            "mov,matroska,webm,ogg,aac","-show_entries","stream=codec_type:format=duration","-of","json",str(audio)],
                           capture_output=True,timeout=60)
    if probe.returncode:
        return PreparedVideo(path,ext,SEPARATE_AUDIO)
    try:
        sidecar = json.loads(probe.stdout)
        streams = [s["codec_type"] for s in sidecar["streams"]]
        seconds=float(info["format"]["duration"])
        audio_seconds=float(sidecar["format"]["duration"])
    except (TypeError,ValueError,KeyError):
        return PreparedVideo(path,ext,SEPARATE_AUDIO)
    if (streams!=["audio"] or not (math.isfinite(seconds) and math.isfinite(audio_seconds))
            or min(seconds,audio_seconds)<=0 or abs(seconds-audio_seconds)>max(0.5,min(2.0,seconds*0.02))):
        return PreparedVideo(path,ext,SEPARATE_AUDIO)
    output_ext = '.mp4' if ext=='.mp4' and audio.suffix.lower() in ('.m4a','.aac','.mp4') else '.mkv'
    merged = path.with_name('audio-'+uuid.uuid4().hex+output_ext)
    local_flags = ["-protocol_whitelist","file,pipe","-format_whitelist","mov,matroska,webm,ogg,aac,avi,asf,mpegts"]
    mux = subprocess.run(["ffmpeg","-nostdin","-v","error","-n",*local_flags,"-i",str(path),*local_flags,
                          "-i",str(audio),"-map","0:v:0","-map","1:a:0","-c","copy",str(merged)],
                         capture_output=True,timeout=1800)
    if mux.returncode == 0 and validate_media(merged,check_parts=False)==output_ext:
        components=tuple({'path':str(p),'bytes':p.stat().st_size} for p in (path,audio))
        return PreparedVideo(merged,output_ext,components=components)
    return PreparedVideo(path,ext,SEPARATE_AUDIO)


@lru_cache(maxsize=1)
def configure_gallery_logging():
    import logging
    from gallery_dl import output
    output.initialize_logging(logging.CRITICAL)


def run_post(queue, url, archived, cookies, max_items=50, *, thread=None, should_pause=None, list_only=False, recovery_keys=None, pacing=None, forum_listing=None, on_link=None, list_links=False, saved_link=None):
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
    if pacing is None and queue is not None:
        pacing = ImagePondPacing(queue.directory)
    if pacing:
        # A positive interval enables gallery-dl retries. The shared clock supplies the host deadline.
        config.set(("extractor", "imagepond"), "sleep-429", 1)
        config.set(("extractor", "imagepond"), "sleep-request", 0.5)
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
    deferred = []
    def walk(extr, source_url, context, ancestors):
        nonlocal capped, paused
        child_index = 0
        embeds = None
        extractor_logger = extr.log
        # Direct iteration needs the same logger adapter as gallery-dl's normal jobs.
        # Goonbox uses its traceback method for optional album metadata warnings.
        job.Job(extr)
        listing_logger = extr.log
        if pacing:
            extr.initialize()
            pacing.bind(extr.session, should_pause)
        for kind, target, meta in extr:
            if paused or (should_pause and should_pause()):
                paused = True
                return
            if kind == Message.Directory:
                if (list_links or list_only and forum_listing is not None) and extr.category == 'socialmediagirlsforum':
                    post = meta.get('post') or {}
                    if str(post.get('id')) == post_id and isinstance(post.get('content'),str):
                        embeds = PostImages()
                        embeds.feed(extr._remove_quotes(post['content']))
                        if forum_listing is not None:
                            forum_listing['post'] = post_id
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
            original_link = target
            if kind == Message.Queue and extr.category == "socialmediagirlsforum":
                target = forum_link_target(target)
            if list_links:
                # Freeze only the root message fields used for archive IDs and transfers.
                # The extractor reuses its metadata dict and the post HTML can be very large.
                fields = {k:meta[k] for k in ("id","type","filename","extension","num","num_internal",
                          "num_external","_http_expected_status") if k in meta}
                fields["post"] = {"id":post_id,"date":when}
                key = imagepond_key(target) if kind == Message.Queue else (
                    extr.category + formatter.parse(extr.archive_fmt).format_map(meta))
                name = str(meta.get("filename") or "")+"."+str(meta.get("extension") or "")
                picture = photo_filename(name) if kind == Message.Url else bool(
                    key and "/video/" not in target and (embeds and key in embeds.items or
                    any(part in target for part in ("/image/","/img/"))))
                if kind == Message.Queue and (original := imagepond_original_key(target)):
                    key, picture = original, True
                if kind == Message.Queue and not picture:
                    host = extractor.find(target) if urlsplit(target).scheme == "https" else None
                    if (host and host.category in HOST_CATEGORIES and host.basecategory == "imagehost"
                            and host.subcategory == "image" and host.archive_fmt == "{token}"):
                        key, picture = host.category + host.token, True
                outcomes.append({"status":"listed","position":position,"target":target,"source":public_source(target),
                                 "direct":kind == Message.Url,"meta":fields,"image_key":key if picture else None,
                                 "original_name":embeds.original(key)[0] if embeds and key else None})
                if kind == Message.Url:
                    outcomes[-1]["media_key"] = key
                if target != original_link:
                    outcomes[-1]["forum_link"] = original_link
                if IMAGEPOND_PLAYER.fullmatch(target) or linked_media_category(target):
                    outcomes[-1]["linked_reader"] = 1
                continue
            if kind == Message.Queue:
                if embeds is not None and (key := imagepond_key(target)):
                    name,original = embeds.original(key)
                    row = dict(key=key,position=position,child=(1,),name=name,date=when,
                               provider_page=target,embedded_original=original)
                    if not name and embeds.originals.get(key):
                        row['conflicting_names'] = True
                    outcomes.append(row)
                    continue
                safe = public_source(target)
                sub = extractor.find(target) if urlsplit(target).scheme == "https" else None
                supported = sub and (sub.category in HOST_CATEGORIES - {"socialmediagirlsforum"} or
                                     sub.category == "directlink" and imagepond_original_key(target) or
                                     sub.category == linked_media_category(target))
                if not supported or safe in ancestors or len(ancestors) >= 6:
                    detail = ("The page links back to an earlier gallery." if safe in ancestors else
                              "The link exceeds the gallery nesting limit." if len(ancestors)>=6 else
                              "Workbench has no supported extractor for this link.")
                    outcomes.append({"status":"unsupported", "source":safe, "position":position,"detail":detail})
                    continue
                player = IMAGEPOND_PLAYER.fullmatch(target)
                if player and sub.category == "imagepond" and sub.subcategory == "user":
                    # Older gallery-dl treats /videos/ID as a username and requests /user/videos/ID.
                    sub.items = lambda h=sub,t=target,i=player[1]: player_items(h,t,i)
                subchild = child + ((child_index,) if context is not None else ())
                child_work = (sub, safe, (position, subchild, when), ancestors | {safe}, target)
                if extr.category == "socialmediagirlsforum" and pacing and imagepond(safe) and pacing.remaining():
                    deferred.append(child_work)
                else:
                    visit_child(child_work)
            elif kind == Message.Url:
                if context is None and on_link:
                    on_link(post_id, position, None)
                if urlsplit(target).scheme not in ("http", "https"):
                    outcomes.append({"status":"unsupported", "source":source_url, "position":position})
                    continue
                metadata = {**meta, "category":extr.category, "subcategory":extr.subcategory}
                key = extr.category + formatter.parse(extr.archive_fmt).format_map(metadata)
                ext = str(metadata.get("extension") or "").lower()
                if getattr(queue,'photos_only',False) and not photo_filename('file.'+ext):
                    with closing(queue.connect()) as db, db:
                        db.execute("INSERT OR IGNORE INTO auto_deferred VALUES(?,?)",(entry_url,post_id))
                    outcomes.append({"key":key,"position":position,"status":"filtered"})
                    continue
                if extr.category in LINKED_CATEGORIES and ext and not (
                    photo_filename("file."+ext) or ext in {"mp4","m4v","mov","mkv","webm","avi","mpeg","mpg","wmv","ts"}
                ):
                    outcomes.append({"status":"unsupported","source":source_url,"position":position,
                                     "detail":"The linked file is not an image or video supported by Workbench."})
                    continue
                if recovery_keys is not None:
                    if key not in recovery_keys:
                        continue
                    if not queue.recovery_allowed(key):
                        outcomes.append({"key":key,"position":position,"status":"protected"})
                        continue
                subpos = child + ((child_index,) if context is not None else ())
                name = ".".join(str(metadata.get(k) or "") for k in ("filename","extension"))
                if list_only:
                    outcomes.append({"key":key,"position":position,"child":subpos,"name":name,"date":when})
                    continue
                queue.observe(key, post_url=url, post_id=post_id, post_date=when, position=position,
                              child=json.dumps(subpos), source_url=source_url if context else public_source(target), initial=archived.get(key, "queued"),
                              original_name=name,
                              entry_url=entry_url)
                stage = "Checking saved file"
                def transfer(scratch):
                    nonlocal stage
                    stage = "Downloading media"
                    prior_base = config.get(("extractor",), "base-directory")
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
                        config.set(("extractor",), "base-directory", prior_base)
                    expected = Path(download.pathfmt.realpath)
                    if download.status:
                        status = f"HTTP {responses[-1]}" if responses and responses[-1]>=400 else "transfer did not complete"
                        raise SourceTransferError(f"Media host: {status}")
                    return staged_media(expected)
                def validate_item(path):
                    nonlocal stage
                    stage = "Validating media"
                    result = validate_media(path)
                    stage = "Saving media"
                    return result
                try:
                    before = queue.stored(key)
                    if recovery_keys is not None:
                        status = queue.receive(key,transfer,validate_item,recover=True)
                    else:
                        status = queue.receive(key,transfer,validate_item) if before in ("queued", "failed") else before
                    outcomes.append({"key":key, "position":position, "child":subpos, "status":"reused" if before=="complete" else status})
                except Exception as error:
                    if isinstance(error, WaitStopped):
                        raise
                    stop_on_storage_error(error)
                    reason = str(error) if isinstance(error, SourceTransferError) or type(error) is ValueError and str(error) in {
                        "The extractor could not finish this download.", "Transfer produced no staged media file.",
                        "Prepared video left its staging folder.", "Unrecognized media extension.",
                        "Transfer produced an empty file.", "Media has no image or video stream.",
                        "Video has no audio stream. Review whether this source is intentionally silent.",
                        "Existing stored file failed its checksum."
                    } else type(error).__name__
                    outcomes.append({"key":key, "position":position,"child":subpos,"name":name,
                                     "host":urlsplit(target).hostname,"stage":stage,
                                     "status":"failed", "error":reason, **failure_fields(error)})
                finally:
                    extr.log = listing_logger
        if context and child_index == 0 and not paused and not capped:
            outcomes.append({"status":"failed","source":source_url,"position":context[0],"child":context[1],
                             "stage":"Reading linked source","error":"The linked source listed no media items."})
    def visit_child(work, links_left=None):
        if on_link and not work[2][1]:
            on_link(post_id, work[2][0], links_left)
        host, source, context, ancestors, target = work
        pos, prefix, when = context
        link = saved_link if saved_link and not prefix else {
            "position":pos,"target":target,"direct":False,"meta":{"post":{"date":when}}}
        archive_check = queue is not None and not list_only and not list_links and recovery_keys is None
        if archive_check and (prefix or not saved_link):
            with closing(queue.connect()) as db, db:
                outcome = local_file_link(queue,db,post_id,link,archived,thread,child_prefix=prefix)
            if outcome:
                outcomes.append(outcome)
                return
        hooks = None
        if archive_check and host.category == "imagepond" and host.subcategory == "file" and source == target:
            host.initialize()
            def check_redirect(response, *args, **kwargs):
                if not response.is_permanent_redirect or urlsplit(response.url).path != urlsplit(source).path or not imagepond(response.url):
                    return
                destination = urljoin(response.url,response.headers["Location"])
                if imagepond_key(destination) not in archived:
                    return
                with closing(queue.connect()) as db, db:
                    outcome = local_file_link(queue,db,post_id,link,archived,thread,child_prefix=prefix,
                                              redirect=(destination,response.status_code))
                if outcome:
                    response.close()
                    raise ArchivedRedirect(outcome)
            hooks = host.session.hooks.setdefault("response",[])
            hooks.append(check_redirect)
        try:
            walk(host,source,context,ancestors)
        except ArchivedRedirect as resolved:
            outcomes.append(resolved.outcome)
        except WaitStopped:
            raise
        except Exception as error:
            stop_on_storage_error(error)
            outcomes.append({"status":"failed", "source":work[1], "position":work[2][0],"child":work[2][1],
                             "stage":"Reading linked source","error":str(error) if isinstance(error,SourceTransferError) else type(error).__name__,**failure_fields(error)})
        finally:
            if hooks is not None:
                hooks.remove(check_redirect)

    try:
        root = extractor.find(url)
        if saved_link is not None:
            kind = Message.Url if saved_link["direct"] else Message.Queue
            fields = dict(saved_link["meta"])
            if kind == Message.Url and "_http_expected_status" in fields:
                fields["_http_validate"] = root._validate
            root.items = lambda: iter([(kind,saved_link["target"],fields)])
        walk(root, url, None, {url})
        for offset, work in enumerate(deferred):
            if paused or capped:
                break
            if should_pause and should_pause():
                raise WaitStopped()
            if max_items is not None and len(outcomes) >= max_items:
                capped = True
                break
            visit_child(work, len(deferred) - offset)
    except WaitStopped:
        paused = True
    except Exception as error:
        stop_on_storage_error(error)
        outcomes.append({"status":"failed", "source":url,"stage":"Reading forum post",
                         "error":type(error).__name__,**failure_fields(error)})
    if capped:
        outcomes.append({"status":"limited"})
    if paused:
        outcomes.append({"status":"paused"})
    if not list_only:
        report = [r for r in outcomes if r["status"] != "listed"] if list_links else outcomes
        if report or not list_links:
            queue.record_attempt(url, report)
    return outcomes


if __name__ == "__main__":
    from download_intake import read_archive
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--collection")
    parser.add_argument("--thread-token", type=lambda value: uuid.UUID(value).hex)
    parser.add_argument("--auto-mode",choices=('photos','both'))
    parser.add_argument("--full-scan",action="store_true")
    parser.add_argument("--retry-failed",action="store_true")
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
    with ExitStack() as worker:
        try:
            worker.enter_context(single_worker(args.state))
        except WorkerBusy:
            raise SystemExit(WorkerBusy.exit_code)
        queue = DownloadQueue(args.state, args.collection)
        if args.thread_token:
            from download_thread import ThreadIndex, fetch_page
            configure_gallery_logging()
            marker = args.state / ("pause-" + args.thread_token)
            index = ThreadIndex(queue, args.post)
            if args.auto_mode:
                queue.auto_source=index.url
                queue.auto_token=args.thread_token
                queue.full_scan=args.full_scan
                queue.photos_only=args.auto_mode=='photos'
            pacing = ImagePondPacing(queue.directory)
            def process(post, link=None):
                return run_post(queue, f"https://forums.socialmediagirls.com/posts/{post}/", keys,
                                args.cookies, None, thread=index.url, should_pause=marker.exists,
                                pacing=pacing, list_links=link is None, saved_link=link)
            phase = index.download(args.thread_token,
                lambda url, page: fetch_page(url, page, args.cookies,with_total=True),
                process, marker.exists, transfer=process, pacing=pacing, retry_failed=args.retry_failed,
                resolve_local=lambda db,post,link: local_file_link(queue,db,post,link,keys,index.url))
            if not args.auto_mode:
                marker.unlink(missing_ok=True)
            if phase == "source_error":
                raise SystemExit(1)
        else:
            print(json.dumps(run_post(queue, args.post, keys, args.cookies, args.limit)))
