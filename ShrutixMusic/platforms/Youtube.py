import asyncio
import os
import re
from typing import Union

import yt_dlp
from pyrogram.enums import MessageEntityType
from pyrogram.types import Message
from py_yt import VideosSearch, Playlist

DOWNLOAD_DIR = "downloads"


def _find_cookiefile() -> str:
    candidates = []
    env = os.environ.get("COOKIES_PATH") or os.environ.get("YOUTUBE_COOKIES") or ""
    if env.strip():
        candidates.append(os.path.abspath(os.path.expanduser(env.strip())))
    candidates.extend(
        [
            os.path.abspath("cookies/Nand.txt"),
            os.path.abspath("cookies/cookies.txt"),
            os.path.abspath("cookies.txt"),
            os.path.abspath("youtube_cookies.txt"),
        ]
    )
    for path in candidates:
        if path and os.path.isfile(path) and os.path.getsize(path) > 50:
            return path
    return ""


COOKIEFILE = _find_cookiefile()
if COOKIEFILE:
    print(f"[youtube] cookies: {COOKIEFILE}")
else:
    print("[youtube] WARNING: no cookie file — YouTube may block downloads")


def _ydl_opts(extra=None):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "nocheckcertificate": True,
        "geo_bypass": True,
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "ios", "tv_embedded", "web"],
            }
        },
    }
    proxy = os.environ.get("YTDLP_PROXY") or os.environ.get("HTTP_PROXY") or ""
    if proxy.strip():
        opts["proxy"] = proxy.strip()
    if COOKIEFILE:
        opts["cookiefile"] = COOKIEFILE
    if extra:
        opts.update(extra)
    return opts


def _thumb(vid: str) -> str:
    if not vid or len(str(vid)) < 6:
        return ""
    return f"https://img.youtube.com/vi/{vid}/hqdefault.jpg"


def _sec_to_min(sec) -> str:
    try:
        sec = int(sec or 0)
    except Exception:
        return "0:00"
    m, s = divmod(max(sec, 0), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


async def _ytsearch(query: str, limit: int = 1) -> list:
    """Reliable search: VideosSearch first, then yt-dlp ytsearch."""
    results = []
    # 1) py_yt / youtube-search-python style
    try:
        vs = VideosSearch(query, limit=limit)
        data = (await vs.next()).get("result") or []
        for item in data:
            vid = item.get("id") or ""
            if not vid:
                continue
            results.append(
                {
                    "id": vid,
                    "title": item.get("title") or "Unknown",
                    "duration": item.get("duration") or "0:00",
                    "link": item.get("link")
                    or f"https://www.youtube.com/watch?v={vid}",
                    "thumb": (item.get("thumbnails") or [{}])[0].get("url", "").split("?")[0]
                    or _thumb(vid),
                }
            )
        if results:
            return results[:limit]
    except Exception as e:
        print(f"[youtube] VideosSearch fail: {e}")

    # 2) yt-dlp ytsearch
    def _run():
        opts = _ydl_opts(
            {
                "skip_download": True,
                "extract_flat": True,
                "noplaylist": True,
            }
        )
        out = []
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
            for e in (info or {}).get("entries") or []:
                if not e:
                    continue
                vid = e.get("id") or ""
                if not vid:
                    continue
                dur = e.get("duration")
                out.append(
                    {
                        "id": vid,
                        "title": e.get("title") or "Unknown",
                        "duration": _sec_to_min(dur) if isinstance(dur, (int, float)) else (str(dur) if dur else "0:00"),
                        "link": e.get("webpage_url")
                        or e.get("url")
                        or f"https://www.youtube.com/watch?v={vid}",
                        "thumb": _thumb(vid),
                    }
                )
        return out

    try:
        results = await asyncio.wait_for(asyncio.to_thread(_run), timeout=40)
        return results[:limit]
    except Exception as e:
        print(f"[youtube] yt-dlp search fail: {e}")
        return []


async def _ytdlp_download(link: str, audio: bool = True) -> str:
    video_id = link.split("v=")[-1].split("&")[0] if "v=" in str(link) else str(link)
    video_id = re.sub(r"[^\w-]", "", video_id)[:20] or "track"
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    url = link if "http" in str(link) else f"https://www.youtube.com/watch?v={video_id}"

    if audio:
        outtmpl = os.path.join(DOWNLOAD_DIR, f"{video_id}.%(ext)s")
        extra = {
            "format": "bestaudio/best",
            "outtmpl": outtmpl,
            "noplaylist": True,
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ],
        }
    else:
        outtmpl = os.path.join(DOWNLOAD_DIR, f"{video_id}.%(ext)s")
        extra = {
            "format": "best[height<=720]/best",
            "outtmpl": outtmpl,
            "noplaylist": True,
        }

    def _run():
        with yt_dlp.YoutubeDL(_ydl_opts(extra)) as ydl:
            info = ydl.extract_info(url, download=True)
            vid = (info or {}).get("id") or video_id
            if audio:
                for ext in ("mp3", "m4a", "webm", "opus", "ogg"):
                    cand = os.path.join(DOWNLOAD_DIR, f"{vid}.{ext}")
                    if os.path.isfile(cand) and os.path.getsize(cand) > 1024:
                        return cand
            else:
                for ext in ("mp4", "mkv", "webm"):
                    cand = os.path.join(DOWNLOAD_DIR, f"{vid}.{ext}")
                    if os.path.isfile(cand) and os.path.getsize(cand) > 1024:
                        return cand
            for name in os.listdir(DOWNLOAD_DIR):
                if name.startswith(str(vid)) and os.path.getsize(
                    os.path.join(DOWNLOAD_DIR, name)
                ) > 1024:
                    return os.path.join(DOWNLOAD_DIR, name)
            return None

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_run), timeout=300 if audio else 600
        )
    except Exception as e:
        print(f"[youtube] yt-dlp fail: {e}")
        return None


def _env_dir(name: str) -> str:
    value = os.environ.get(name, "").strip()
    return os.path.abspath(os.path.expanduser(value)) if value else ""


AUDIO_DOWNLOAD_PATH = _env_dir("AUDIO_DOWNLOAD_PATH")
VIDEO_DOWNLOAD_PATH = _env_dir("VIDEO_DOWNLOAD_PATH")
AUDIO_EXTENSIONS = ("webm", "m4a", "mp3", "ogg")
VIDEO_EXTENSIONS = ("mp4", "mkv", "webm")


def is_external_path(path) -> bool:
    if not path:
        return False
    full = os.path.abspath(str(path))
    for base in (AUDIO_DOWNLOAD_PATH, VIDEO_DOWNLOAD_PATH):
        if base and full.startswith(base + os.sep):
            return True
    return False


def _find_external(directory: str, video_id: str, extensions):
    if not directory:
        return None
    for ext in extensions:
        path = os.path.join(directory, f"{video_id}.{ext}")
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            return path
    return None


def time_to_seconds(time):
    stringt = str(time)
    return sum(int(x) * 60 ** i for i, x in enumerate(reversed(stringt.split(":"))))


async def _download_media(link: str, kind: str, timeout: int) -> str:
    video_id = link.split("v=")[-1].split("&")[0] if "v=" in str(link) else str(link)
    if not video_id or len(video_id) < 3:
        return None

    is_audio = kind == "audio"
    external = AUDIO_DOWNLOAD_PATH if is_audio else VIDEO_DOWNLOAD_PATH
    extensions = AUDIO_EXTENSIONS if is_audio else VIDEO_EXTENSIONS

    if external:
        found = _find_external(external, video_id, extensions)
        if found:
            return found

    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    cached = os.path.join(DOWNLOAD_DIR, f"{video_id}.{'mp3' if is_audio else 'mp4'}")
    if os.path.exists(cached) and os.path.getsize(cached) > 0:
        return cached

    print(f"[youtube] yt-dlp download ({kind})...")
    return await _ytdlp_download(link, audio=is_audio)


async def download_song(link: str) -> str:
    return await _download_media(link, "audio", 300)


async def download_video(link: str) -> str:
    return await _download_media(link, "video", 600)


async def get_autoplay(video_id: str, timeout: int = 25, retries: int = 2) -> list:
    video_id = (
        video_id.split("v=")[-1].split("&")[0] if "v=" in str(video_id) else str(video_id)
    )
    if not video_id or len(video_id) < 3:
        return []
    hits = await _ytsearch(f"https://www.youtube.com/watch?v={video_id}", limit=1)
    title = hits[0]["title"] if hits else video_id
    related = await _ytsearch(title, limit=8)
    tracks = []
    for r in related:
        if r["id"] == video_id:
            continue
        tracks.append(
            {
                "id": r["id"],
                "title": r["title"],
                "duration": r["duration"],
                "url": r["link"],
                "thumb": r["thumb"],
            }
        )
        if len(tracks) >= 6:
            break
    return tracks


class YouTubeAPI:
    def __init__(self):
        self.base = "https://www.youtube.com/watch?v="
        self.regex = r"(?:youtube\.com|youtu\.be)"
        self.status = "https://www.youtube.com/oembed?url="
        self.listbase = "https://youtube.com/playlist?list="
        self.reg = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")

    async def exists(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        return bool(re.search(self.regex, link))

    async def url(self, message_1: Message) -> Union[str, None]:
        messages = [message_1]
        if message_1.reply_to_message:
            messages.append(message_1.reply_to_message)
        for message in messages:
            if message.entities:
                for entity in message.entities:
                    if entity.type == MessageEntityType.URL:
                        text = message.text or message.caption
                        return text[entity.offset : entity.offset + entity.length]
            elif message.caption_entities:
                for entity in message.caption_entities:
                    if entity.type == MessageEntityType.TEXT_LINK:
                        return entity.url
        return None

    async def details(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in str(link):
            link = link.split("&")[0]
        hits = await _ytsearch(link, limit=1)
        if not hits:
            raise ValueError("No track details")
        r = hits[0]
        duration_min = r["duration"]
        duration_sec = int(time_to_seconds(duration_min)) if duration_min else 0
        return r["title"], duration_min, duration_sec, r["thumb"], r["id"]

    async def title(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in str(link):
            link = link.split("&")[0]
        hits = await _ytsearch(link, limit=1)
        return hits[0]["title"] if hits else None

    async def duration(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in str(link):
            link = link.split("&")[0]
        hits = await _ytsearch(link, limit=1)
        return hits[0]["duration"] if hits else None

    async def thumbnail(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in str(link):
            link = link.split("&")[0]
        hits = await _ytsearch(link, limit=1)
        return hits[0]["thumb"] if hits else None

    async def video(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in str(link):
            link = link.split("&")[0]
        try:
            downloaded_file = await download_video(link)
            if downloaded_file:
                return 1, downloaded_file
            return 0, "Video download failed"
        except Exception as e:
            return 0, f"Video download error: {e}"

    async def playlist(self, link, limit, user_id, videoid: Union[bool, str] = None):
        if videoid:
            link = self.listbase + link
        if "&" in str(link):
            link = link.split("&")[0]
        try:
            plist = await Playlist.get(link)
        except Exception:
            return []
        videos = plist.get("videos") or []
        ids = []
        for data in videos[:limit]:
            if not data:
                continue
            vid = data.get("id")
            if not vid:
                continue
            ids.append(vid)
        return ids

    async def track(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in str(link):
            link = link.split("&")[0]
        hits = await _ytsearch(link, limit=1)
        if not hits:
            raise ValueError("FAILED TO FETCH TRACK DETAILS")
        r = hits[0]
        track_details = {
            "title": r["title"],
            "link": r["link"],
            "vidid": r["id"],
            "duration_min": r["duration"],
            "thumb": r["thumb"] or _thumb(r["id"]),
        }
        return track_details, r["id"]

    async def formats(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in str(link):
            link = link.split("&")[0]
        ydl = yt_dlp.YoutubeDL(_ydl_opts())
        with ydl:
            formats_available = []
            r = ydl.extract_info(link, download=False)
            for format in r["formats"]:
                try:
                    if "dash" not in str(format["format"]).lower():
                        formats_available.append(
                            {
                                "format": format["format"],
                                "filesize": format.get("filesize"),
                                "format_id": format["format_id"],
                                "ext": format["ext"],
                                "format_note": format["format_note"],
                                "yturl": link,
                            }
                        )
                except Exception:
                    continue
        return formats_available, link

    async def slider(self, link: str, query_type: int, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + link
        if "&" in str(link):
            link = link.split("&")[0]
        hits = await _ytsearch(link, limit=10)
        if not hits or query_type >= len(hits):
            raise ValueError("No slider results")
        r = hits[query_type]
        return r["title"], r["duration"], r["thumb"], r["id"]

    async def download(
        self,
        link: str,
        mystic,
        video: Union[bool, str] = None,
        videoid: Union[bool, str] = None,
        songaudio: Union[bool, str] = None,
        songvideo: Union[bool, str] = None,
        format_id: Union[bool, str] = None,
        title: Union[bool, str] = None,
    ) -> str:
        if videoid:
            link = self.base + link
        try:
            if video:
                downloaded_file = await download_video(link)
            else:
                downloaded_file = await download_song(link)
            if downloaded_file:
                return downloaded_file, True
            return None, False
        except Exception:
            return None, False


YouTube = YouTubeAPI()
