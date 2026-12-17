# ShrutixMusic/plugins/bot/welcome.py
"""
Group welcome card — image + caption + buttons
Adapted for Renu-music / ShrutixMusic from ArtistBots welcome plugin.

Commands:
  /welcome on|off|enable|disable
"""

from __future__ import annotations

import asyncio
import html
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import aiohttp
from PIL import Image, ImageDraw, ImageFont, ImageOps
from pyrogram import filters
from pyrogram.enums import ChatMemberStatus
from pyrogram.errors import TopicClosed
from pyrogram.types import ChatMemberUpdated, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
from config import BANNED_USERS, adminlist
from ShrutixMusic import nand
from ShrutixMusic.core.mongo import mongodb
from ShrutixMusic.logging import LOGGER
from ShrutixMusic.misc import SUDOERS

log = LOGGER(__name__)

_ASSETS = Path(__file__).resolve().parents[2] / "assets"
FALLBACK_PIC = str(_ASSETS / "ShrutixMusic.png")
FONT_BOLD = str(_ASSETS / "font.ttf")
FONT_REG = str(_ASSETS / "font2.ttf")

BTN_VIEW = "View Member"
BTN_ADD = "Add me to your group"

CAPTION_TXT = """✨ <b>WELCOME</b> ✨
🥀 <b>{chat_title}</b> 🥀

╔═══════════════════╗
║ 👤 <b>Name</b> : {mention}
║ 🆔 <b>ID</b> : <code>{uid}</code>
║ 🔗 <b>Username</b> : {uname}
║ 🌐 <b>Members</b> : {count}
╚═══════════════════╝

Enjoy the music 🎵"""

JOIN_THRESHOLD = 20
TIME_WINDOW = 10
COOL_MINUTES = 5
WELCOME_LIMIT = 5

last_messages: dict[int, list] = {}
_bg_tasks: set = set()
_card_sem: Optional[asyncio.Semaphore] = None
_http: Optional[aiohttp.ClientSession] = None


def _col():
    return mongodb.welcome


async def is_on(chat_id: int) -> bool:
    doc = await _col().find_one({"_id": chat_id}, {"state": 1})
    return (doc or {}).get("state", "on") == "on"


async def set_state(chat_id: int, flag: str) -> None:
    if flag not in ("on", "off"):
        raise ValueError("flag must be on/off")
    update: dict = {"$set": {"state": flag}}
    if flag == "on":
        update["$unset"] = {"cool_until": ""}
    await _col().update_one({"_id": chat_id}, update, upsert=True)


async def bump(chat_id: int, time_window: int = 8) -> int:
    now = datetime.now(timezone.utc)
    doc = await _col().find_one({"_id": chat_id}, {"last_ts": 1, "join_cnt": 1})
    last_ts: Optional[datetime] = doc.get("last_ts") if doc else None
    if last_ts and last_ts.tzinfo is None:
        last_ts = last_ts.replace(tzinfo=timezone.utc)
    if last_ts and (now - last_ts).total_seconds() <= time_window:
        cnt = int(doc.get("join_cnt") or 0) + 1
    else:
        cnt = 1
    await _col().update_one(
        {"_id": chat_id},
        {"$set": {"last_ts": now, "join_cnt": cnt}},
        upsert=True,
    )
    return cnt


async def cool(chat_id: int, cool_minutes: int = 10) -> None:
    now = datetime.now(timezone.utc)
    await _col().update_one(
        {"_id": chat_id},
        {"$set": {"state": "off", "cool_until": now + timedelta(minutes=cool_minutes)}},
        upsert=True,
    )


async def auto_on(chat_id: int) -> bool:
    now = datetime.now(timezone.utc)
    doc = await _col().find_one({"_id": chat_id}, {"cool_until": 1})
    cool_until: Optional[datetime] = (doc or {}).get("cool_until")
    if cool_until and cool_until.tzinfo is None:
        cool_until = cool_until.replace(tzinfo=timezone.utc)
    if cool_until and now >= cool_until:
        await _col().update_one(
            {"_id": chat_id},
            {"$set": {"state": "on"}, "$unset": {"cool_until": ""}},
            upsert=True,
        )
        return True
    return False


def _cooldown_minutes(burst: int, threshold: int = JOIN_THRESHOLD, base: int = COOL_MINUTES) -> int:
    if burst < threshold:
        return 0
    extra = max(0, burst - threshold)
    return min(60, base + extra * 2)


def _get_session() -> aiohttp.ClientSession:
    global _http
    if _http is None or _http.closed:
        _http = aiohttp.ClientSession()
    return _http


def styled_button(text: str, url: str, style: str | None = None) -> dict:
    btn = {"text": text, "url": url}
    if style:
        btn["style"] = style
    return btn


def _to_markup(buttons: list[list[dict]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(b["text"], url=b["url"]) for b in row] for row in buttons]
    )


async def _send_media_colored(chat_id: int, path: str, caption: str, buttons: list[list[dict]]):
    token = getattr(config, "BOT_TOKEN", None)
    if not token:
        return None
    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    try:
        form = aiohttp.FormData()
        form.add_field("chat_id", str(chat_id))
        form.add_field("caption", caption)
        form.add_field("parse_mode", "HTML")
        form.add_field("reply_markup", json.dumps({"inline_keyboard": buttons}))
        with open(path, "rb") as f:
            form.add_field("photo", f.read(), filename="welcome.png", content_type="image/png")
        session = _get_session()
        async with session.post(url, data=form, timeout=aiohttp.ClientTimeout(total=30)) as resp:
            data = await resp.json()
        if data.get("ok"):
            res = data["result"]
            return {"chat_id": res["chat"]["id"], "message_id": res["message_id"]}
        log.warning(f"Welcome colored send failed: {data.get('description')}")
    except Exception as e:
        log.warning(f"Welcome colored send error: {e}")
    return None


def _font(path: str, size: int):
    try:
        if path and os.path.isfile(path):
            return ImageFont.truetype(path, size)
    except Exception:
        pass
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except Exception:
        return ImageFont.load_default()


def _circle(im: Image.Image, d: int) -> Image.Image:
    im = ImageOps.fit(im.convert("RGB"), (d, d), Image.LANCZOS).convert("RGBA")
    k = 4
    mask = Image.new("L", (d * k, d * k), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, d * k - 1, d * k - 1), fill=255)
    im.putalpha(mask.resize((d, d), Image.LANCZOS))
    return im


def build_pic(av: str, fn: str, uid: int, un: str) -> str:
    W, H = 1200, 675
    card = Image.new("RGB", (W, H), (20, 16, 40))
    draw = ImageDraw.Draw(card)
    for y in range(H):
        r = int(30 + 40 * y / H)
        g = int(20 + 10 * y / H)
        b = int(60 + 80 * y / H)
        draw.line([(0, y), (W, y)], fill=(r, g, b))

    panel = Image.new("RGBA", (W - 80, H - 80), (255, 255, 255, 28))
    card.paste(panel, (40, 40), panel)

    d = 220
    try:
        av_im = Image.open(av)
    except Exception:
        av_im = Image.new("RGB", (d, d), (80, 60, 120))
    circ = _circle(av_im, d)
    ring = Image.new("RGBA", (d + 16, d + 16), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse((0, 0, d + 15, d + 15), outline=(180, 100, 255), width=6)
    ax, ay = 90, (H - d) // 2
    card_rgba = card.convert("RGBA")
    card_rgba.alpha_composite(ring, (ax - 8, ay - 8))
    card_rgba.alpha_composite(circ, (ax, ay))
    card = card_rgba.convert("RGB")
    draw = ImageDraw.Draw(card)

    title_f = _font(FONT_BOLD, 48)
    name_f = _font(FONT_BOLD, 42)
    row_f = _font(FONT_REG, 28)
    small_f = _font(FONT_REG, 24)

    tx = 360
    draw.text((tx, 120), "WELCOME", font=title_f, fill=(230, 210, 255))
    name = (fn or "User")[:28]
    draw.text((tx, 200), name, font=name_f, fill=(255, 255, 255))
    draw.text((tx, 280), f"ID  : {uid}", font=row_f, fill=(210, 200, 230))
    uname_line = f"User: @{un}" if un and un != "No Username" else f"User: {un}"
    draw.text((tx, 330), uname_line, font=row_f, fill=(210, 200, 230))
    draw.text((tx, 420), "Renu Music • Enjoy the vibe", font=small_f, fill=(180, 160, 220))

    bx0, by0, bx1, by1 = 120, ay + d - 30, 280, ay + d + 20
    draw.rounded_rectangle([bx0, by0, bx1, by1], radius=20, fill=(120, 60, 200))
    draw.text((bx0 + 28, by0 + 8), "JOINED", font=small_f, fill=(255, 255, 255))

    os.makedirs("downloads", exist_ok=True)
    path = f"downloads/welcome_{uid}.png"
    card.save(path, quality=95)
    return path


def _get_card_sem() -> asyncio.Semaphore:
    global _card_sem
    if _card_sem is None:
        _card_sem = asyncio.Semaphore(3)
    return _card_sem


@nand.on_message(filters.command(["welcome"]) & filters.group & ~BANNED_USERS)
async def welcome_toggle(_, m: Message):
    if not m.from_user:
        return

    admins = adminlist.get(m.chat.id) or []
    if m.from_user.id not in SUDOERS and m.from_user.id not in admins:
        try:
            mem = await nand.get_chat_member(m.chat.id, m.from_user.id)
            is_adm = mem.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)
        except Exception:
            is_adm = False
        if not is_adm:
            return await m.reply_text("❌ Only admins can use this command.")

    state = "enabled" if await is_on(m.chat.id) else "disabled"
    if len(m.command) < 2 or m.command[1].lower() not in ("on", "off", "enable", "disable"):
        return await m.reply_text(
            f"👋 Welcome messages: <b>{state}</b>\n\n"
            "<b>Usage:</b>\n"
            "▸ <code>/welcome on</code>\n"
            "▸ <code>/welcome off</code>"
        )

    flag = "on" if m.command[1].lower() in ("on", "enable") else "off"
    await set_state(m.chat.id, flag)
    await m.reply_text(
        "✅ Welcome messages enabled." if flag == "on" else "✅ Welcome messages disabled."
    )


@nand.on_chat_member_updated(filters.group, group=-3)
async def welcome_handler(client, update: ChatMemberUpdated):
    old = update.old_chat_member
    new = update.new_chat_member
    cid = update.chat.id

    if not (new and new.status == ChatMemberStatus.MEMBER):
        return
    if new.user and new.user.id == client.me.id:
        return

    valid_old = (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED)
    if old and old.status not in valid_old:
        return

    if not await is_on(cid):
        if await auto_on(cid):
            try:
                await client.send_message(cid, "**Welcome messages re-enabled.**")
            except TopicClosed:
                return
            except Exception:
                pass
        else:
            return

    burst = await bump(cid, TIME_WINDOW)
    if burst >= JOIN_THRESHOLD:
        minutes = _cooldown_minutes(burst, JOIN_THRESHOLD, COOL_MINUTES)
        await cool(cid, minutes)
        try:
            return await client.send_message(
                cid,
                f"**Massive join detected (x{burst}). Welcome disabled for {minutes} minutes.**",
            )
        except Exception:
            return

    task = asyncio.create_task(_send_welcome(client, update, new.user))
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


async def _send_welcome(client, update: ChatMemberUpdated, user) -> None:
    cid = update.chat.id
    avatar = img = None
    pp_path = f"downloads/pp_{user.id}.png"
    try:

        async def _get_avatar():
            if not user.photo:
                return FALLBACK_PIC if os.path.isfile(FALLBACK_PIC) else None
            try:
                got = await asyncio.wait_for(
                    client.download_media(user.photo.big_file_id, file_name=pp_path),
                    timeout=10,
                )
                return got or FALLBACK_PIC
            except Exception:
                return FALLBACK_PIC if os.path.isfile(FALLBACK_PIC) else None

        async def _count():
            try:
                return await client.get_chat_members_count(cid)
            except Exception:
                return "?"

        avatar, members = await asyncio.gather(_get_avatar(), _count())
        if not avatar or not os.path.isfile(str(avatar)):
            os.makedirs("downloads", exist_ok=True)
            ph = f"downloads/ph_{user.id}.png"
            Image.new("RGB", (256, 256), (90, 70, 140)).save(ph)
            avatar = ph

        name = user.first_name or "User"
        uname_txt = user.username or "No Username"
        async with _get_card_sem():
            img = await asyncio.to_thread(build_pic, str(avatar), name, user.id, uname_txt)

        uname_disp = f"@{html.escape(user.username)}" if user.username else "No Username"
        caption = CAPTION_TXT.format(
            chat_title=html.escape(str(update.chat.title or "Group")),
            mention=user.mention,
            uid=user.id,
            uname=uname_disp,
            count=members,
        )

        bot_user = getattr(nand, "username", None) or (client.me.username if client.me else "")
        buttons = [
            [styled_button(BTN_VIEW, f"tg://user?id={user.id}", "primary")],
            [
                styled_button(
                    BTN_ADD,
                    f"https://t.me/{bot_user}?startgroup=true" if bot_user else "https://t.me/",
                    "success",
                )
            ],
        ]

        try:
            sent = await _send_media_colored(cid, img, caption, buttons)
            if not sent:
                sent = await client.send_photo(
                    cid, img, caption=caption, reply_markup=_to_markup(buttons)
                )
        except TopicClosed:
            return

        last_messages.setdefault(cid, []).append(sent)
        if len(last_messages[cid]) > WELCOME_LIMIT:
            old_msg = last_messages[cid].pop(0)
            try:
                if isinstance(old_msg, dict):
                    await client.delete_messages(old_msg["chat_id"], old_msg["message_id"])
                elif old_msg:
                    await old_msg.delete()
            except Exception:
                pass

    except TopicClosed:
        return
    except Exception as e:
        log.warning(f"Welcome card failed in {cid}: {e}")
        try:
            await client.send_message(cid, f"🎉 Welcome, {user.mention}!")
        except Exception:
            return
    finally:
        for f in (avatar, img, pp_path, f"downloads/ph_{user.id}.png"):
            if not f:
                continue
            fp = str(f)
            if os.path.exists(fp) and str(_ASSETS) not in os.path.abspath(fp):
                try:
                    os.remove(fp)
                except Exception:
                    pass
