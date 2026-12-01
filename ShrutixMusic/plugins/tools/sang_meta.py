"""
📜 Sang Meta — local name / username history

/sg  (reply to user)
/sg @username
/sg <user_id>

Tracks name + username changes seen by the bot in groups.
"""
from __future__ import annotations

import html
from datetime import datetime
from typing import Optional

from pyrogram import filters
from pyrogram.types import Message

from ShrutixMusic import nand
from ShrutixMusic.core.mongo import mongodb
from config import BANNED_USERS

sangdb = mongodb.sang_meta


def _now() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")


async def _record_user(user) -> None:
    if not user or getattr(user, "is_bot", False):
        return
    uid = int(user.id)
    name = (user.first_name or "") + (f" {user.last_name}" if user.last_name else "")
    name = name.strip() or "Unknown"
    uname = (user.username or "").lower() or None

    doc = await sangdb.find_one({"_id": uid})
    if not doc:
        await sangdb.insert_one(
            {
                "_id": uid,
                "names": [{"value": name, "at": _now()}],
                "usernames": [{"value": uname, "at": _now()}] if uname else [],
                "last_name": name,
                "last_username": uname,
                "updated": _now(),
            }
        )
        return

    updates = {}
    if name and name != doc.get("last_name"):
        names = list(doc.get("names") or [])
        names.append({"value": name, "at": _now()})
        updates["names"] = names[-30:]
        updates["last_name"] = name
    if uname and uname != doc.get("last_username"):
        usernames = list(doc.get("usernames") or [])
        usernames.append({"value": uname, "at": _now()})
        updates["usernames"] = usernames[-30:]
        updates["last_username"] = uname
    if updates:
        updates["updated"] = _now()
        await sangdb.update_one({"_id": uid}, {"$set": updates})


async def _resolve_target(client, message: Message):
    if message.reply_to_message and message.reply_to_message.from_user:
        return message.reply_to_message.from_user

    if len(message.command) < 2:
        return None

    raw = message.command[1].strip().lstrip("@")
    try:
        if raw.isdigit() or (raw.startswith("-") and raw[1:].isdigit()):
            return await client.get_users(int(raw))
        return await client.get_users(raw)
    except Exception:
        return None


@nand.on_message(filters.group & filters.incoming & ~filters.service, group=77)
async def sang_watcher(client, message: Message):
    """Silently learn names when users talk in groups."""
    try:
        if message.from_user:
            await _record_user(message.from_user)
        if message.reply_to_message and message.reply_to_message.from_user:
            await _record_user(message.reply_to_message.from_user)
    except Exception:
        pass


@nand.on_message(filters.command(["sg", "sang", "sangmata", "history"]) & ~BANNED_USERS)
async def sg_cmd(client, message: Message):
    target = await _resolve_target(client, message)
    if not target:
        await message.reply_text(
            "📜 <b>Sang Meta</b>\n\n"
            "• Reply: <code>/sg</code>\n"
            "• <code>/sg @username</code>\n"
            "• <code>/sg user_id</code>\n\n"
            "Bot groups me dekhe hue name / username changes dikhata hai."
        )
        return

    await _record_user(target)
    doc = await sangdb.find_one({"_id": target.id}) or {}

    full = (target.first_name or "") + (
        f" {target.last_name}" if target.last_name else ""
    )
    uname = f"@{target.username}" if target.username else "No username"
    mention = target.mention if hasattr(target, "mention") else html.escape(full.strip())

    names = doc.get("names") or [{"value": full.strip() or "Unknown", "at": _now()}]
    usernames = doc.get("usernames") or (
        [{"value": target.username, "at": _now()}] if target.username else []
    )

    name_lines = []
    for i, item in enumerate(reversed(names[-15:]), 1):
        name_lines.append(
            f"  <code>{i:02d}</code> {html.escape(str(item.get('value', '?')))}"
            f"  <i>{html.escape(str(item.get('at', '')))}</i>"
        )
    user_lines = []
    for i, item in enumerate(reversed(usernames[-15:]), 1):
        val = item.get("value") or "—"
        user_lines.append(
            f"  <code>{i:02d}</code> @{html.escape(str(val))}"
            f"  <i>{html.escape(str(item.get('at', '')))}</i>"
        )

    text = (
        f"📜 <b>Sang Meta History</b>\n"
        f"{'─' * 22}\n\n"
        f"👤 {mention}\n"
        f"🆔 <code>{target.id}</code>\n"
        f"🔗 {uname}\n"
        f"✅ Premium: {'Yes' if getattr(target, 'is_premium', False) else 'No'}\n\n"
        f"<b>📝 Name history</b> ({len(names)})\n"
        + ("\n".join(name_lines) or "  —")
        + f"\n\n<b>🔖 Username history</b> ({len(usernames)})\n"
        + ("\n".join(user_lines) or "  —")
        + f"\n\n🕐 Tracked: <code>{html.escape(str(doc.get('updated', _now())))}</code>"
    )

    try:
        photo = None
        if target.photo:
            try:
                photo = await client.download_media(target.photo.big_file_id)
            except Exception:
                photo = None
        if photo:
            await message.reply_photo(photo, caption=text[:1024])
        else:
            await message.reply_text(text)
    except Exception:
        await message.reply_text(text)
