"""BabiesIQ Music API helper — https://api.babiesiq.tech"""
from __future__ import annotations

import asyncio
import os
import re

try:
    import aiohttp
except Exception:
    aiohttp = None

DOWNLOAD_DIR = "downloads"


def _cfg():
    try:
        from config import MUSIC_API_URL, MUSIC_API_KEY, ENABLE_MUSIC_API

        try:
            from config import STREAM_MODE
        except Exception:
            STREAM_MODE = False
    except Exception:
        MUSIC_API_URL = (
            os.getenv("MUSIC_API_URL")
            or os.getenv("BASE_URL")
            or "https://api.babiesiq.tech"
        ).rstrip("/")
        MUSIC_API_KEY = os.getenv("MUSIC_API_KEY") or os.getenv("API_KEY") or ""
        ENABLE_MUSIC_API = True
        STREAM_MODE = False
    return MUSIC_API_URL, MUSIC_API_KEY, ENABLE_MUSIC_API, STREAM_MODE


async def babiesiq_download(link: str, audio: bool = True, extract_video_id=None):
    MUSIC_API_URL, MUSIC_API_KEY, ENABLE_MUSIC_API, STREAM_MODE = _cfg()
    if not ENABLE_MUSIC_API:
        return None
    key = (MUSIC_API_KEY or "").strip()
    if not key:
        print("[babiesiq] no API key — set MUSIC_API_KEY or API_KEY")
        return None
    base = (MUSIC_API_URL or "https://api.babiesiq.tech").rstrip("/")
    low = base.lower().replace("http://", "https://")
    if low in ("https://babiesiq.tech", "https://www.babiesiq.tech"):
        base = "https://api.babiesiq.tech"

    vid = ""
    if extract_video_id:
        try:
            vid = extract_video_id(link) or ""
        except Exception:
            vid = ""
    if not vid:
        s = str(link).strip()
        if re.match(r"^[\w-]{11}$", s):
            vid = s
        elif "v=" in s:
            vid = s.split("v=")[-1].split("&")[0]
        else:
            vid = s
    if not vid or len(str(vid)) < 2:
        return None

    kind = "song" if audio else "video"
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    pure_id = vid if re.match(r"^[\w-]{11}$", str(vid)) else ""
    file_path = os.path.join(
        DOWNLOAD_DIR, f"{pure_id or 'track'}.{'mp3' if audio else 'mp4'}"
    )
    if pure_id and os.path.isfile(file_path) and os.path.getsize(file_path) > 50000:
        return os.path.abspath(file_path)

    if aiohttp is None:
        return None

    from urllib.parse import quote

    q = quote(str(vid), safe="")
    k = quote(key, safe="")
    endpoint = (
        f"{base}/api/{kind}?query={q}&api={k}"
        if STREAM_MODE
        else f"{base}/api/{kind}?query={q}&download=true&api={k}"
    )

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                endpoint, timeout=aiohttp.ClientTimeout(total=90)
            ) as response:
                print(f"[babiesiq] GET /api/{kind} status={response.status}")
                if response.status != 200:
                    print(f"[babiesiq] error: {(await response.text())[:300]}")
                    return None
                data = await response.json(content_type=None)
                stream_url = (
                    (data or {}).get("stream")
                    or (data or {}).get("url")
                    or (data or {}).get("download")
                )
                if not stream_url:
                    print(f"[babiesiq] no stream: {str(data)[:200]}")
                    return None
                if (data or {}).get("type") == "live" or STREAM_MODE:
                    return stream_url

                for _ in range(30):
                    try:
                        async with session.get(
                            stream_url,
                            timeout=aiohttp.ClientTimeout(total=12),
                            headers={"Range": "bytes=0-1"},
                        ) as pr:
                            if pr.status in (200, 206):
                                break
                            if pr.status in (204, 423, 404, 410):
                                await asyncio.sleep(2)
                                continue
                            break
                    except Exception:
                        await asyncio.sleep(1)

                tmp = file_path + ".part"
                async with session.get(
                    stream_url, timeout=aiohttp.ClientTimeout(total=180)
                ) as fr:
                    if fr.status not in (200, 206):
                        return None
                    with open(tmp, "wb") as f:
                        async for chunk in fr.content.iter_chunked(256 * 1024):
                            if chunk:
                                f.write(chunk)
                if not os.path.exists(tmp) or os.path.getsize(tmp) < 50000:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                    return None
                if os.path.exists(file_path):
                    try:
                        os.remove(file_path)
                    except OSError:
                        pass
                os.replace(tmp, file_path)
                print(f"[babiesiq] OK {file_path}")
                return os.path.abspath(file_path)
    except Exception as e:
        print(f"[babiesiq] fail: {type(e).__name__}: {e}")
        return None
