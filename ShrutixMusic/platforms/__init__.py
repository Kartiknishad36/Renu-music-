from .Apple import AppleAPI
from .Carbon import CarbonAPI
from .Resso import RessoAPI
from .Soundcloud import SoundAPI
from .Spotify import SpotifyAPI
from .Telegram import TeleAPI
from .Youtube import YouTubeAPI

# BabiesIQ Music API — prefer api.babiesiq.tech for downloads
try:
    from . import Youtube as _ytmod
    from .babiesiq_api import babiesiq_download

    _orig_ytdlp = _ytmod._ytdlp_download

    async def _ytdlp_with_babiesiq(link: str, audio: bool = True):
        try:
            path = await babiesiq_download(
                link, audio=audio, extract_video_id=_ytmod.extract_video_id
            )
            if path:
                return path
        except Exception as e:
            print(f"[babiesiq] skip: {e}")
        return await _orig_ytdlp(link, audio=audio)

    _ytmod._ytdlp_download = _ytdlp_with_babiesiq

    async def _artistbots_to_babiesiq(link: str, audio: bool = True):
        return await babiesiq_download(
            link, audio=audio, extract_video_id=_ytmod.extract_video_id
        )

    if hasattr(_ytmod, "_artistbots_download"):
        _ytmod._artistbots_download = _artistbots_to_babiesiq

    print("[babiesiq] download hook active → https://api.babiesiq.tech")
except Exception as e:
    print(f"[babiesiq] hook not loaded: {e}")
