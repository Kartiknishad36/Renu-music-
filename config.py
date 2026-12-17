import re
from os import getenv

from dotenv import load_dotenv
from pyrogram import filters

load_dotenv()

# Get it from my.telegram.org
API_ID = int(getenv("API_ID", "0"))
API_HASH = getenv("API_HASH")

## Get it from @BotFather in Telegram.
BOT_TOKEN = getenv("BOT_TOKEN")

# BabiesIQ Music API — https://babiesiq.tech
# API host: https://api.babiesiq.tech
# Song:  GET {URL}/api/song?query=<id_or_query>&download=true&api=<KEY>
# Video: GET {URL}/api/video?query=<id_or_query>&download=true&api=<KEY>
# Response JSON: { "stream": "<url>", ... }
MUSIC_API_URL = (
    getenv("MUSIC_API_URL")
    or getenv("BASE_URL")
    or getenv("BABIESIQ_API_URL")
    or getenv("ARTISTBOTS_API_URL")
    or getenv("SHRUTI_API_URL")
    or "https://api.babiesiq.tech"
).rstrip("/")
MUSIC_API_KEY = (
    getenv("MUSIC_API_KEY")
    or getenv("API_KEY")
    or getenv("BABIESIQ_API_KEY")
    or getenv("ARTISTBOTS_KEY")
    or getenv("SHRUTI_API_KEY")
    or ""
)
ENABLE_MUSIC_API = (getenv("ENABLE_API", "True") or "True").lower() in ("1", "true", "yes", "on")
STREAM_MODE = (getenv("STREAM_MODE", "False") or "False").lower() in ("1", "true", "yes", "on")

# Database
MONGO_DB_URI = getenv("MONGO_DB_URI", None)

## Your group id & owner id
OWNER_ID = int(getenv("OWNER_ID", "0"))
LOGGER_ID = int(getenv("LOGGER_ID", "0"))

# Duration limit (minutes) — high for movies / long tracks
# Set DURATION_LIMIT=0 in env for effectively unlimited (capped at 12h safety)
_dur = getenv("DURATION_LIMIT", "480")
DURATION_LIMIT_MIN = int(_dur) if str(_dur).isdigit() else 480
if DURATION_LIMIT_MIN <= 0:
    DURATION_LIMIT_MIN = 720  # 12 hours safety cap

# Heroku
HEROKU_APP_NAME = getenv("HEROKU_APP_NAME")
HEROKU_API_KEY = getenv("HEROKU_API_KEY", "")

UPSTREAM_REPO = getenv(
    "UPSTREAM_REPO",
    "https://github.com/Kartiknishad36/Renu-music-",
)
UPSTREAM_BRANCH = getenv("UPSTREAM_BRANCH", "main")
GIT_TOKEN = getenv("GIT_TOKEN", None)

SUPPORT_CHANNEL = getenv(
    "SUPPORT_CHANNEL",
    "https://t.me/+k9V1wmOSBgcyYWI1",
)

SUPPORT_CHAT = getenv(
    "SUPPORT_CHAT",
    "https://t.me/+k9V1wmOSBgcyYWI1",
)

AUTO_LEAVING_ASSISTANT = getenv(
    "AUTO_LEAVING_ASSISTANT",
    "False",
).lower() == "true"

# Spotify (optional)
SPOTIFY_CLIENT_ID = getenv("SPOTIFY_CLIENT_ID")
SPOTIFY_CLIENT_SECRET = getenv("SPOTIFY_CLIENT_SECRET")

# Higher playlist fetch for longer queues
PLAYLIST_FETCH_LIMIT = int(getenv("PLAYLIST_FETCH_LIMIT", "50"))

TG_AUDIO_FILESIZE_LIMIT = int(
    getenv("TG_AUDIO_FILESIZE_LIMIT", "104857600")
)
TG_VIDEO_FILESIZE_LIMIT = int(
    getenv("TG_VIDEO_FILESIZE_LIMIT", "1073741824")
)

# Assistant string sessions
STRING1 = getenv("STRING_SESSION")
STRING2 = getenv("STRING_SESSION2")
STRING3 = getenv("STRING_SESSION3")
STRING4 = getenv("STRING_SESSION4")
STRING5 = getenv("STRING_SESSION5")

BANNED_USERS = filters.user()
adminlist = {}
lyrical = {}
votemode = {}
autoclean = []
confirmer = {}

START_IMG_URL = getenv(
    "START_IMG_URL",
    "https://graph.org/file/7557c0e0e0c1708f62d6a-6892ea881cc1555c83.jpg",
)

PING_IMG_URL = getenv(
    "PING_IMG_URL",
    "https://graph.org/file/f35df5dd605d76ff790b7-953db0f3e71a2e5a1a.jpg",
)

PLAYLIST_IMG_URL = "https://te.legra.ph/file/4ec5ae4381dffb039b4ef.jpg"
STATS_IMG_URL = "https://te.legra.ph/file/e906c2def5afe8a9b9120.jpg"
TELEGRAM_AUDIO_URL = "https://te.legra.ph/file/6298d377ad3eb46711644.jpg"
TELEGRAM_VIDEO_URL = "https://te.legra.ph/file/6298d377ad3eb46711644.jpg"
STREAM_IMG_URL = "https://te.legra.ph/file/bd995b032b6bd263e2cc9.jpg"
SOUNCLOUD_IMG_URL = "https://te.legra.ph/file/bb0ff85f2dd44070ea519.jpg"
YOUTUBE_IMG_URL = "https://te.legra.ph/file/6298d377ad3eb46711644.jpg"
SPOTIFY_ARTIST_IMG_URL = "https://te.legra.ph/file/37d163a2f75e0d3b403d6.jpg"
SPOTIFY_ALBUM_IMG_URL = "https://te.legra.ph/file/b35fd1dfca73b950b1b05.jpg"
SPOTIFY_PLAYLIST_IMG_URL = "https://te.legra.ph/file/95b3ca7993bbfaf993dcb.jpg"


def time_to_seconds(time):
    stringt = str(time)
    return sum(
        int(x) * 60 ** i
        for i, x in enumerate(reversed(stringt.split(":")))
    )


DURATION_LIMIT = int(
    time_to_seconds(f"{DURATION_LIMIT_MIN}:00")
)


if SUPPORT_CHANNEL:
    if not re.match("(?:http|https)://", SUPPORT_CHANNEL):
        raise SystemExit(
            "[ERROR] SUPPORT_CHANNEL url must start with https://"
        )

if SUPPORT_CHAT:
    if not re.match("(?:http|https)://", SUPPORT_CHAT):
        raise SystemExit(
            "[ERROR] SUPPORT_CHAT url must start with https://"
        )
