import asyncio
import os
import re
from typing import Union
from urllib.parse import quote

import yt_dlp
from pyrogram.enums import MessageEntityType
from pyrogram.types import Message

try:
    import aiohttp
except Exception:
    aiohttp = None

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

try:
    from config import MUSIC_API_URL, MUSIC_API_KEY
except Exception:
    MUSIC_API_URL = (
        os.getenv("MUSIC_API_URL")
        or os.getenv("ARTISTBOTS_API_URL")
        or "https://api.artistbotsapi.bond"
    ).rstrip("/")
    MUSIC_API_KEY = (
        os.getenv("MUSIC_API_KEY")
        or os.getenv("ARTISTBOTS_KEY")
        or os.getenv("SHRUTI_API_KEY")
        or ""
    )

_TRACK_CACHE: dict = {}

_PIPED = [
    "https://pipedapi.kavin.rocks",
    "https://pipedapi.adminforge.de",
    "https://pipedapi.nosebs.ru",
]
_INVIDIOUS = [
    "https://inv.nadeko.net",
    "https://yewtu.be",
    "https://invidious.nerdvpn.de",
]


def _find_cookiefile() -> str:
    candidates = []
    env = os.environ.get("COOKIES_PATH") or os.environ.get("YOUTUBE_COOKIES") or ""
    if env.strip():
        candidates.append(os.path.abspath(os.path.expanduser(env.strip())))
    for p in ("cookies/Nand.txt", "cookies/cookies.txt", "cookies.txt", "youtube_cookies.txt"):
        candidates.append(os.path.abspath(p))
    for path in candidates:
        if path and os.path.isfile(path) and os.path.getsize(path) > 50:
            return path
    return ""


COOKIEFILE = _find_cookiefile()
print(f"[youtube] cookies: {COOKIEFILE or 'none'}")
print(f"[youtube] music_api: {MUSIC_API_URL} key={'set' if MUSIC_API_KEY else 'missing'}")


def _ydl_opts(extra=None):
    opts = {
        "quiet": True,
        "no_warnings": True,
        "nocheckcertificate": True,
        "geo_bypass": True,
        "socket_timeout": 30,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_args": {"youtube": {"player_client": ["android", "ios", "web"]}},
    }
    proxy = (os.environ.get("YTDLP_PROXY") or os.environ.get("HTTP_PROXY") or "").strip()
    if proxy:
        opts["proxy"] = proxy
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
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def time_to_seconds(time):
    try:
        return sum(int(x) * 60 ** i for i, x in enumerate(reversed(str(time or "0").split(":"))))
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


def _pack(vid, title, duration="0:00", link=None, thumb=None):
    return {
        "id": vid,
        "title": title or "Unknown",
        "duration": duration or "0:00",
        "link": link or _watch_url(vid),
        "thumb": thumb or _thumb(vid),
    }


async def _http_json(url: str, timeout: float = 12):
    if aiohttp is None:
        return None
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=timeout),
                headers={"User-Agent": "Mozilla/5.0"},
            ) as resp:
                if resp.status != 200:
                    return None
                return await resp.json(content_type=None)
    except Exception as e:
        print(f"[youtube] http fail: {e}")
        return None


async def _artistbots_download(link: str, audio: bool = True):
    """Official ArtistBots: GET /download?url=<id>&type=audio|video&api_key=<KEY>"""
    try:
        from config import MUSIC_API_URL, MUSIC_API_KEY, ENABLE_MUSIC_API
    except Exception:
        MUSIC_API_URL = (
            os.getenv("MUSIC_API_URL")
            or os.getenv("ARTISTBOTS_API_URL")
            or "https://api.artistbotsapi.bond"
        ).rstrip("/")
        MUSIC_API_KEY = (
            os.getenv("MUSIC_API_KEY")
            or os.getenv("ARTISTBOTS_KEY")
            or os.getenv("SHRUTI_API_KEY")
            or ""
        )
        ENABLE_MUSIC_API = True

    if not ENABLE_MUSIC_API:
        return None
    key = (MUSIC_API_KEY or "").strip()
    if not key:
        print("[artistbots] no API key (set MUSIC_API_KEY or ARTISTBOTS_KEY)")
        return None
    base = (MUSIC_API_URL or "https://api.artistbotsapi.bond").rstrip("/")
    if base.lower().replace("http://", "https://") in (
        "https://artistbotsapi.bond",
        "https://www.artistbotsapi.bond",
    ):
        base = "https://api.artistbotsapi.bond"

    try:
        vid = extract_video_id(link) or ""
    except Exception:
        vid = ""
    if not vid:
        s = str(link).strip()
        if re.match(r"^[\w-]{11}$", s):
            vid = s
    if not vid or len(vid) < 3:
        print(f"[artistbots] invalid video id from {link!r}")
        return None

    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    file_ext = ".mp3" if audio else ".mp4"
    file_path = os.path.join(DOWNLOAD_DIR, f"{vid}{file_ext}")
    if os.path.isfile(file_path) and os.path.getsize(file_path) > 2048:
        with open(file_path, "rb") as f:
            head = f.read(8)
        if head[:1] not in (b"{", b"[", b"<"):
            return os.path.abspath(file_path)

    if aiohttp is None:
        print("[artistbots] aiohttp missing")
        return None

    params = {"url": vid, "type": "audio" if audio else "video", "api_key": key}
    endpoint = f"{base}/download"
    tmp_path = file_path + ".part"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                endpoint,
                params=params,
                timeout=aiohttp.ClientTimeout(total=300),
            ) as response:
                print(f"[artistbots] GET {endpoint} status={response.status}")
                if response.status != 200:
                    try:
                        print(f"[artistbots] error: {(await response.text())[:300]}")
                    except Exception:
                        pass
                    return None
                ctype = (response.headers.get("content-type") or "").lower()
                if any(t in ctype for t in ("json", "html", "text/")):
                    print(f"[artistbots] non-media: {(await response.text())[:300]!r}")
                    return None
                with open(tmp_path, "wb") as f:
                    async for chunk in response.content.iter_chunked(256 * 1024):
                        if chunk:
                            f.write(chunk)
                if not os.path.exists(tmp_path) or os.path.getsize(tmp_path) < 2048:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                    return None
                with open(tmp_path, "rb") as f:
                    head = f.read(512).lstrip()
                if head[:1] in (b"{", b"[", b"<") or head[:5].lower() in (b"error", b"<!doc"):
                    print(f"[artistbots] bad payload: {head[:120]!r}")
                    os.remove(tmp_path)
                    return None
                if os.path.exists(file_path):
                    try:
                        os.remove(file_path)
                    except OSError:
                        pass
                os.replace(tmp_path, file_path)
                mb = os.path.getsize(file_path) / (1024 * 1024)
                print(f"[artistbots] OK {file_path} ({mb:.2f} MB)")
                return os.path.abspath(file_path)
    except Exception as e:
        print(f"[artistbots] fail: {type(e).__name__}: {e}")
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        return None


async def _oembed(vid: str):
    data = await _http_json(
        f"https://www.youtube.com/oembed?url={_watch_url(vid)}&format=json", timeout=10
    )
    if not data:
        return None
    return _pack(
        vid,
        data.get("title") or "Unknown",
        "0:00",
        _watch_url(vid),
        data.get("thumbnail_url") or _thumb(vid),
    )


async def _info_from_id(vid: str):
    if not vid:
        return None
    if vid in _TRACK_CACHE:
        return _TRACK_CACHE[vid]
    try:

        def _run():
            with yt_dlp.YoutubeDL(_ydl_opts({"skip_download": True, "noplaylist": True})) as ydl:
                return ydl.extract_info(_watch_url(vid), download=False)

        info = await asyncio.wait_for(asyncio.to_thread(_run), timeout=35)
        if info:
            dur = info.get("duration") or 0
            out = _pack(
                info.get("id") or vid,
                info.get("title") or "Unknown",
                _sec_to_min(dur),
                info.get("webpage_url") or _watch_url(vid),
                _thumb(info.get("id") or vid),
            )
            out["duration_sec"] = int(dur) if dur else 0
            _TRACK_CACHE[vid] = out
            return out
    except Exception as e:
        print(f"[youtube] ytdlp info fail: {e}")
    out = await _oembed(vid)
    if out:
        _TRACK_CACHE[vid] = out
        return out
    return None


async def _search_piped(query: str, limit: int) -> list:
    out = []
    q = quote(query)
    for base in _PIPED:
        data = await _http_json(f"{base}/search?q={q}&filter=videos", timeout=10)
        if not data:
            continue
        items = data if isinstance(data, list) else data.get("items") or []
        for it in items:
            vid = it.get("id") or ""
            if not vid and it.get("url"):
                vid = extract_video_id("https://youtube.com" + str(it.get("url")))
            if not vid or len(vid) != 11:
                continue
            dur = it.get("duration")
            duration = (
                _sec_to_min(dur) if isinstance(dur, (int, float)) else (str(dur) if dur else "0:00")
            )
            out.append(_pack(vid, it.get("title") or "Unknown", duration))
            if len(out) >= limit:
                return out
        if out:
            return out
    return out


async def _search_invidious(query: str, limit: int) -> list:
    out = []
    q = quote(query)
    for base in _INVIDIOUS:
        data = await _http_json(f"{base}/api/v1/search?q={q}&type=video", timeout=10)
        if not isinstance(data, list):
            continue
        for it in data:
            vid = it.get("videoId") or ""
            if not vid:
                continue
            dur = it.get("lengthSeconds") or 0
            out.append(_pack(vid, it.get("title") or "Unknown", _sec_to_min(dur)))
            if len(out) >= limit:
                return out
        if out:
            return out
    return out


async def _ytsearch(query: str, limit: int = 1) -> list:
    q = (query or "").strip()
    if not q:
        return []
    vid = extract_video_id(q)
    if vid:
        info = await _info_from_id(vid)
        if info:
            return [info]

    if VideosSearch is not None:
        try:
            vs = VideosSearch(q, limit=limit)
            data = (await vs.next()).get("result") or []
            results = []
            for item in data:
                vid = item.get("id") or ""
                if not vid:
                    continue
                results.append(
                    _pack(
                        vid,
                        item.get("title") or "Unknown",
                        item.get("duration") or "0:00",
                        item.get("link") or _watch_url(vid),
                        (item.get("thumbnails") or [{}])[0].get("url", "").split("?")[0]
                        or _thumb(vid),
                    )
                )
            if results:
                return results[:limit]
        except Exception as e:
            print(f"[youtube] VideosSearch: {e}")

    def _run():
        with yt_dlp.YoutubeDL(
            _ydl_opts(
                {"skip_download": True, "extract_flat": "in_playlist", "noplaylist": True}
            )
        ) as ydl:
            info = ydl.extract_info(f"ytsearch{limit}:{q}", download=False)
            out = []
            for e in (info or {}).get("entries") or []:
                if not e:
                    continue
                vid = e.get("id") or ""
                if not vid:
                    continue
                dur = e.get("duration")
                out.append(
                    _pack(
                        vid,
                        e.get("title") or "Unknown",
                        _sec_to_min(dur)
                        if isinstance(dur, (int, float))
                        else (str(dur) if dur else "0:00"),
                        e.get("webpage_url") or _watch_url(vid),
                    )
                )
            return out

    try:
        results = await asyncio.wait_for(asyncio.to_thread(_run), timeout=30)
        if results:
            return results[:limit]
    except Exception as e:
        print(f"[youtube] ytdlp search: {e}")

    for searcher in (_search_piped, _search_invidious):
        try:
            results = await searcher(q, limit)
            if results:
                print(f"[youtube] OK {searcher.__name__}")
                return results[:limit]
        except Exception as e:
            print(f"[youtube] {searcher.__name__}: {e}")
    return []


def _is_audio_file(path: str) -> bool:
    if not path or not os.path.isfile(path) or os.path.getsize(path) < 2048:
        return False
    low = path.lower()
    if low.endswith((".mp4", ".mkv", ".avi", ".mov")):
        return False
    return low.endswith((".m4a", ".webm", ".opus", ".ogg", ".mp3", ".flac", ".wav"))


def _find_cached(vid: str, audio: bool):
    if not vid:
        return None
    exts = ("m4a", "webm", "opus", "ogg", "mp3") if audio else ("mp4", "mkv", "webm")
    for ext in exts:
        cand = os.path.join(DOWNLOAD_DIR, f"{vid}.{ext}")
        if audio and not _is_audio_file(cand):
            continue
        if os.path.isfile(cand) and os.path.getsize(cand) > 2048:
            return os.path.abspath(cand)
    return None


def _download_once(url: str, vid: str, audio: bool, use_ffmpeg: bool):
    outtmpl = os.path.join(DOWNLOAD_DIR, f"{vid}.%(ext)s")
    if audio and not use_ffmpeg:
        extra = {
            "format": "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio[acodec=opus]/bestaudio[vcodec=none]/bestaudio",
            "outtmpl": outtmpl,
            "noplaylist": True,
        }
    elif audio and use_ffmpeg:
        extra = {
            "format": "bestaudio/best",
            "outtmpl": outtmpl,
            "noplaylist": True,
            "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "m4a", "preferredquality": "128"}
            ],
        }
    else:
        extra = {
            "format": "best[height<=720][ext=mp4]/best[height<=720]/best",
            "outtmpl": outtmpl,
            "noplaylist": True,
        }
    with yt_dlp.YoutubeDL(_ydl_opts(extra)) as ydl:
        info = ydl.extract_info(url, download=True)
        got = (info or {}).get("id") or vid
        for ext in ("m4a", "webm", "opus", "ogg", "mp3", "mp4", "mkv"):
            cand = os.path.join(DOWNLOAD_DIR, f"{got}.{ext}")
            if not os.path.isfile(cand) or os.path.getsize(cand) <= 2048:
                continue
            if audio and not _is_audio_file(cand):
                continue
            return os.path.abspath(cand)
        try:
            prepared = ydl.prepare_filename(info)
            base, _ = os.path.splitext(prepared)
            for ext in (".m4a", ".webm", ".opus", ".mp3", ""):
                cand = base + ext if ext else prepared
                if audio and _is_audio_file(cand):
                    return os.path.abspath(cand)
                if not audio and os.path.isfile(cand) and os.path.getsize(cand) > 2048:
                    return os.path.abspath(cand)
        except Exception:
            pass
    return None


async def _ytdlp_download(link: str, audio: bool = True):
    try:
        ab = await _artistbots_download(link, audio=audio)
        if ab:
            return ab
    except Exception as e:
        print(f"[artistbots] skip: {e}")

    vid = extract_video_id(link) or re.sub(r"[^\w-]", "", str(link))[:20] or "track"
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    url = link if "http" in str(link) else _watch_url(vid)
    cached = _find_cached(vid, audio)
    if cached:
        return cached

    def _run():
        if audio:
            try:
                p = _download_once(url, vid, True, False)
                if p:
                    return p
            except Exception as e:
                print(f"[youtube] pure audio: {e}")
            try:
                return _download_once(url, vid, True, True)
            except Exception as e:
                print(f"[youtube] ffmpeg audio: {e}")
            return None
        try:
            return _download_once(url, vid, False, False)
        except Exception as e:
            print(f"[youtube] video: {e}")
            return None

    try:
        path = await asyncio.wait_for(asyncio.to_thread(_run), timeout=200 if audio else 320)
        print(f"[youtube] download → {path}")
        return path
    except Exception as e:
        print(f"[youtube] download err: {e}")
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
            f = await download_video(link)
            return (1, f) if f else (0, "Video download failed")
        except Exception as e:
            return 0, str(e)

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
        ids = []
        for data in (plist.get("videos") or [])[: int(limit)]:
            if data and data.get("id"):
                ids.append(data["id"])
        return ids

    async def track(self, link: str, videoid: Union[bool, str] = None):
        raw = str(link or "").strip()
        if videoid:
            raw = self.base + raw
        if "&" in raw and "list=" not in raw.split("&")[0]:
            raw = raw.split("&")[0]
        print(f"[youtube] track() query={raw!r}")
        vid = extract_video_id(raw)
        info = await _info_from_id(vid) if vid else None
        if not info:
            hits = await _ytsearch(raw, limit=1)
            info = hits[0] if hits else None
        if not info and vid:
            hits = await _ytsearch(vid, limit=1)
            info = hits[0] if hits else None
        if not info:
            print("[youtube] track() ALL methods failed")
            raise ValueError("FAILED TO FETCH TRACK DETAILS")
        print(f"[youtube] track() OK id={info['id']}")
        return {
            "title": info["title"],
            "link": info.get("link") or _watch_url(info["id"]),
            "vidid": info["id"],
            "duration_min": info.get("duration") or "0:00",
            "thumb": info.get("thumb") or _thumb(info["id"]),
        }, info["id"]

    async def formats(self, link: str, videoid: Union[bool, str] = None):
        if videoid:
            link = self.base + str(link)
        if "&" in str(link):
            link = str(link).split("&")[0]

        def _run():
            with yt_dlp.YoutubeDL(_ydl_opts()) as ydl:
                r = ydl.extract_info(link, download=False)
                out = []
                for format in r.get("formats") or []:
                    try:
                        if "dash" not in str(format.get("format", "")).lower():
                            out.append(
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
                return out, link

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
            file = await (download_video(link) if video else download_song(link))
            if file and not video and not _is_audio_file(file):
                return None, False
            if file:
                return file, True
            return None, False
        except Exception as e:
            print(f"[youtube] download(): {e}")
            return None, False


YouTube = YouTubeAPI()
