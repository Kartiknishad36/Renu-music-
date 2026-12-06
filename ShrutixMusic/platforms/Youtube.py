import asyncio
import os
import re
from typing import Union

import yt_dlp
from pyrogram.enums import MessageEntityType
from pyrogram.types import Message

try:
    from py_yt import VideosSearch, Playlist
except Exception:
    try:
        from youtubesearchpython.__future__ import VideosSearch, Playlist
    except Exception:
        VideosSearch = None
        Playlist = None

DOWNLOAD_DIR = "downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

_TRACK_CACHE: dict = {}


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
    print("[youtube] no cookie file — set COOKIES_PATH if YouTube blocks")


def _ydl_opts(extra=None):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "nocheckcertificate": True,
        "geo_bypass": True,
        "socket_timeout": 25,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_args": {
            "youtube": {
                "player_client": ["android", "ios", "web"],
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


def time_to_seconds(time):
    stringt = str(time or "0")
    parts = stringt.split(":")
    try:
        return sum(int(x) * 60 ** i for i, x in enumerate(reversed(parts)))
    except Exception:
        return 0


_VID_RE = re.compile(
    r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|embed/|shorts/|live/|v/)|[?&]v=)([\w-]{11})"
)
_ID_ONLY = re.compile(r"^[\w-]{11}$")


def extract_video_id(link: str) -> str:
    if not link:
        return ""
    s = str(link).strip()
    m = _VID_RE.search(s)
    if m:
        return m.group(1)
    if _ID_ONLY.match(s):
        return s
    if "v=" in s:
        try:
            return s.split("v=")[1].split("&")[0][:11]
        except Exception:
            pass
    return ""


def _watch_url(vid: str) -> str:
    return f"https://www.youtube.com/watch?v={vid}"


async def _extract_info(url: str, download: bool = False):
    def _run():
        with yt_dlp.YoutubeDL(
            _ydl_opts({"skip_download": not download, "noplaylist": True})
        ) as ydl:
            return ydl.extract_info(url, download=download)

    return await asyncio.wait_for(asyncio.to_thread(_run), timeout=45)


async def _info_from_id(vid: str):
    if not vid:
        return None
    if vid in _TRACK_CACHE:
        return _TRACK_CACHE[vid]
    url = _watch_url(vid)
    try:
        info = await _extract_info(url, download=False)
        if not info:
            return None
        dur = info.get("duration") or 0
        out = {
            "id": info.get("id") or vid,
            "title": info.get("title") or "Unknown",
            "duration": _sec_to_min(dur),
            "duration_sec": int(dur) if dur else 0,
            "link": info.get("webpage_url") or url,
            "thumb": _thumb(info.get("id") or vid),
        }
        _TRACK_CACHE[vid] = out
        return out
    except Exception as e:
        print(f"[youtube] extract_info fail {vid}: {e}")
        return None


async def _ytsearch(query: str, limit: int = 1) -> list:
    q = (query or "").strip()
    if not q:
        return []

    vid = extract_video_id(q)
    if vid:
        info = await _info_from_id(vid)
        if info:
            return [info]

    results = []
    if VideosSearch is not None:
        try:
            vs = VideosSearch(q, limit=limit)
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
                        "link": item.get("link") or _watch_url(vid),
                        "thumb": (item.get("thumbnails") or [{}])[0]
                        .get("url", "")
                        .split("?")[0]
                        or _thumb(vid),
                    }
                )
            if results:
                return results[:limit]
        except Exception as e:
            print(f"[youtube] VideosSearch fail: {e}")

    def _run():
        opts = _ydl_opts(
            {"skip_download": True, "extract_flat": "in_playlist", "noplaylist": True}
        )
        out = []
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"ytsearch{limit}:{q}", download=False)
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
                        "duration": _sec_to_min(dur)
                        if isinstance(dur, (int, float))
                        else (str(dur) if dur else "0:00"),
                        "link": e.get("webpage_url") or _watch_url(vid),
                        "thumb": _thumb(vid),
                    }
                )
        return out

    try:
        results = await asyncio.wait_for(asyncio.to_thread(_run), timeout=35)
        return results[:limit]
    except Exception as e:
        print(f"[youtube] yt-dlp search fail: {e}")
        return []


async def _ytdlp_download(link: str, audio: bool = True):
    """Download to local file. Audio = pure audio only (fixes NoAudioSourceFound)."""
    vid = extract_video_id(link)
    if not vid:
        vid = re.sub(r"[^\w-]", "", str(link))[:20] or "track"
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    url = link if "http" in str(link) else _watch_url(vid)

    # cache
    for ext in (("m4a", "webm", "opus", "ogg", "mp3") if audio else ("mp4", "mkv", "webm")):
        cand = os.path.join(DOWNLOAD_DIR, f"{vid}.{ext}")
        if os.path.isfile(cand) and os.path.getsize(cand) > 2048:
            return cand

    outtmpl = os.path.join(DOWNLOAD_DIR, f"{vid}.%(ext)s")

    if audio:
        # NEVER download progressive mp4 (itag 18) — pytgcalls AudioPiped fails on it
        extra = {
            "format": (
                "bestaudio[ext=m4a]/"
                "bestaudio[acodec^=mp4a]/"
                "bestaudio[acodec=opus]/"
                "bestaudio[vcodec=none]/"
                "bestaudio/"
                "best[vcodec=none]"
            ),
            "outtmpl": outtmpl,
            "noplaylist": True,
            # keep as-is, no slow mp3 convert
            "postprocessors": [],
        }
    else:
        extra = {
            "format": "best[height<=720][ext=mp4]/best[height<=720]/best",
            "outtmpl": outtmpl,
            "noplaylist": True,
        }

    def _run():
        with yt_dlp.YoutubeDL(_ydl_opts(extra)) as ydl:
            info = ydl.extract_info(url, download=True)
            got = (info or {}).get("id") or vid
            # reject accidental video/mp4 as "audio"
            for name in sorted(os.listdir(DOWNLOAD_DIR), reverse=True):
                if not name.startswith(str(got)):
                    continue
                path = os.path.join(DOWNLOAD_DIR, name)
                if os.path.getsize(path) <= 2048:
                    continue
                if audio and name.lower().endswith((".mp4", ".mkv")):
                    # progressive video — not usable as audio source
                    try:
                        os.remove(path)
                    except Exception:
                        pass
                    continue
                return path
            try:
                prepared = ydl.prepare_filename(info)
                if prepared and os.path.isfile(prepared) and os.path.getsize(prepared) > 2048:
                    if audio and prepared.lower().endswith((".mp4", ".mkv")):
                        return None
                    return prepared
            except Exception:
                pass
            return None

    try:
        path = await asyncio.wait_for(
            asyncio.to_thread(_run), timeout=180 if audio else 300
        )
        if path:
            print(f"[youtube] downloaded: {path}")
        return path
    except Exception as e:
        print(f"[youtube] download fail: {e}")
        return None


def _env_dir(name: str) -> str:
    value = os.environ.get(name, "").strip()
    return os.path.abspath(os.path.expanduser(value)) if value else ""


AUDIO_DOWNLOAD_PATH = _env_dir("AUDIO_DOWNLOAD_PATH")
VIDEO_DOWNLOAD_PATH = _env_dir("VIDEO_DOWNLOAD_PATH")


def is_external_path(path) -> bool:
    if not path:
        return False
    full = os.path.abspath(str(path))
    for base in (AUDIO_DOWNLOAD_PATH, VIDEO_DOWNLOAD_PATH):
        if base and full.startswith(base + os.sep):
            return True
    return False


async def download_song(link: str):
    """Always local audio file — no googlevideo stream URL (NoAudioSourceFound)."""
    return await _ytdlp_download(link, audio=True)


async def download_video(link: str):
    return await _ytdlp_download(link, audio=False)


async def get_autoplay(video_id: str, timeout: int = 25, retries: int = 2) -> list:
    video_id = extract_video_id(video_id) or str(video_id)
    if not video_id or len(video_id) < 3:
        return []
    info = await _info_from_id(video_id)
    title = info["title"] if info else video_id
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
            link = self.base + str(link)
        return bool(re.search(self.regex, str(link or ""))) or bool(
            extract_video_id(str(link or ""))
        )

    async def url(self, message_1: Message) -> Union[str, None]:
        messages = [message_1]
        if message_1.reply_to_message:
            messages.append(message_1.reply_to_message)
        for message in messages:
            text = message.text or message.caption or ""
            if message.entities:
                for entity in message.entities:
                    if entity.type == MessageEntityType.URL:
                        return text[entity.offset : entity.offset + entity.length]
                    if entity.type == MessageEntityType.TEXT_LINK and entity.url:
                        return entity.url
            if message.caption_entities:
                for entity in message.caption_entities:
                    if entity.type == MessageEntityType.TEXT_LINK and entity.url:
                        return entity.url
        return None

    async def details(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + str(link)
        link = str(link).split("&")[0] if "&" in str(link) else str(link)
        vid = extract_video_id(link)
        info = await _info_from_id(vid) if vid else None
        if not info:
            hits = await _ytsearch(link, limit=1)
            if not hits:
                raise ValueError("No track details")
            info = hits[0]
        duration_min = info.get("duration") or "0:00"
        duration_sec = int(info.get("duration_sec") or time_to_seconds(duration_min))
        return info["title"], duration_min, duration_sec, info["thumb"], info["id"]

    async def title(self, link: str, videoid: Union[bool, str] = None):
        t, *_ = await self.details(link, videoid)
        return t

    async def duration(self, link: str, videoid: Union[bool, str] = None):
        _, d, *_ = await self.details(link, videoid)
        return d

    async def thumbnail(self, link: str, videoid: Union[bool, str] = None):
        *_, thumb, _id = await self.details(link, videoid)
        return thumb

    async def video(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + str(link)
        try:
            downloaded_file = await download_video(link)
            if downloaded_file:
                return 1, downloaded_file
            return 0, "Video download failed"
        except Exception as e:
            return 0, f"Video download error: {e}"

    async def playlist(self, link, limit, user_id, videoid: Union[bool, str] = None):
        if videoid:
            link = self.listbase + str(link)
        if "&" in str(link):
            link = str(link).split("&")[0]
        if Playlist is None:
            return []
        try:
            plist = await Playlist.get(link)
        except Exception:
            return []
        videos = plist.get("videos") or []
        ids = []
        for data in videos[: int(limit)]:
            if not data:
                continue
            vid = data.get("id")
            if vid:
                ids.append(vid)
        return ids

    async def track(self, link: str, videoid: Union[bool, str] = None):
        raw = str(link or "").strip()
        if videoid:
            raw = self.base + raw
        if "&" in raw and "list=" not in raw.split("&")[0]:
            raw = raw.split("&")[0]

        vid = extract_video_id(raw)
        info = None
        if vid:
            info = await _info_from_id(vid)
        if not info:
            hits = await _ytsearch(raw, limit=1)
            if hits:
                info = hits[0]
        if not info and vid:
            hits = await _ytsearch(vid, limit=1)
            if hits:
                info = hits[0]

        if not info:
            raise ValueError("FAILED TO FETCH TRACK DETAILS")

        track_details = {
            "title": info["title"],
            "link": info.get("link") or _watch_url(info["id"]),
            "vidid": info["id"],
            "duration_min": info.get("duration") or "0:00",
            "thumb": info.get("thumb") or _thumb(info["id"]),
        }
        return track_details, info["id"]

    async def formats(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + str(link)
        if "&" in str(link):
            link = str(link).split("&")[0]

        def _run():
            ydl = yt_dlp.YoutubeDL(_ydl_opts())
            formats_available = []
            r = ydl.extract_info(link, download=False)
            for format in r.get("formats") or []:
                try:
                    if "dash" not in str(format.get("format", "")).lower():
                        formats_available.append(
                            {
                                "format": format.get("format"),
                                "filesize": format.get("filesize"),
                                "format_id": format.get("format_id"),
                                "ext": format.get("ext"),
                                "format_note": format.get("format_note"),
                                "yturl": link,
                            }
                        )
                except Exception:
                    continue
            return formats_available, link

        return await asyncio.to_thread(_run)

    async def slider(self, link: str, query_type: int, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + str(link)
        hits = await _ytsearch(str(link), limit=10)
        if not hits or int(query_type) >= len(hits):
            raise ValueError("No slider results")
        r = hits[int(query_type)]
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
    ):
        if videoid:
            link = self.base + str(link)
        try:
            if video:
                downloaded_file = await download_video(link)
            else:
                downloaded_file = await download_song(link)
            if downloaded_file:
                return downloaded_file, True
            return None, False
        except Exception as e:
            print(f"[youtube] download() error: {e}")
            return None, False


YouTube = YouTubeAPI()
