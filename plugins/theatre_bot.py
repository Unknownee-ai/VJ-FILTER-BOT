# Don't Remove Credit @VJ_Bots
# Subscribe YouTube Channel For Amazing Bot @Tech_VJ
# Ask Doubt on telegram @KingVJ01

import asyncio
import logging
import re
import html
from datetime import datetime

from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors import FloodWait, UserIsBlocked, PeerIdInvalid
from pyrogram.handlers import MessageHandler, CallbackQueryHandler

from info import (
    API_ID, API_HASH, SECOND_BOT_TOKEN, SECOND_BOT_USERNAME,
    THEATRE_CHANNEL, ADMINS
)
from utils import get_size
from database.ia_filterdb import get_search_results
from database.theatre_db import (
    save_theatre_print, get_theatre_by_file_id, get_theatre_by_movie,
    get_all_theatre_prints, remove_theatre_print,
    get_stale_entries, mark_stale_alerted, is_movie_registered,
    count_entries, get_all_movies
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

CAM_MARKERS = [
    "CAM", "HDCAM", "CAMRIP", "HDTS", "HDTC", "TS", "TELESYNC",
    "THEATRE", "THEATER", "PREDVD", "PRE-DVD", "TELECINE", "TC"
]

QUALITY_MARKERS = [
    "1080P", "720P", "480P", "360P", "2160P", "4K", "HDR", "SDR",
    "WEBRIP", "WEB-DL", "WEB", "BLURAY", "BRRIP", "HDTV",
    "X264", "X265", "HEVC", "AVC", "AAC", "DDP", "DD+", "DD",
    "MKV", "MP4"
]


def sanitize(text):
    return html.escape(str(text or ""), quote=False)


def extract_movie_info(file_name):
    if not file_name:
        return "", ""
    name = file_name
    name = re.sub(r'\[[^\]]*\]', ' ', name)
    name = re.sub(r'\([^\)]*\)', ' ', name)
    name = re.sub(r'https?://\S+', ' ', name)
    name = re.sub(r'@\S+', ' ', name)
    name = re.sub(r'www\.\S+', ' ', name)
    name = re.sub(r'[._\-]', ' ', name)
    name = re.sub(r'\s+', ' ', name).strip()

    year_match = re.search(r'\b(19\d{2}|20\d{2})\b', name)
    year = year_match.group(0) if year_match else ""
    if year:
        name = name.replace(year, ' ', 1)

    tokens = name.split()
    movie_tokens = []
    for tok in tokens:
        up = tok.upper()
        if up in CAM_MARKERS or up in QUALITY_MARKERS:
            break
        movie_tokens.append(tok)

    movie = ' '.join(movie_tokens).strip()
    if len(movie.split()) > 6:
        movie = ' '.join(movie.split()[:6])
    return movie, year


def get_media_size(media):
    try:
        return int(media.file_size or 0)
    except Exception:
        return 0


async def check_ott_exists_in_main(query):
    try:
        files, _, _ = await get_search_results(
            chat_id=0, query=query, max_results=50, filter=True
        )
    except Exception as e:
        logger.exception(f"OTT check error: {e}")
        return False, []
    if not files:
        return False, []
    ott_files = []
    for f in files:
        fname = (f.get('file_name') or '').upper()
        if any(m in fname for m in CAM_MARKERS):
            continue
        ott_files.append(f)
    return bool(ott_files), ott_files


def build_caption(name, size):
    return (
        f"<b>🎬 {sanitize(name)}</b>\n\n"
        f"📦 <b>Size:</b> <code>{get_size(size)}</code>\n\n"
        f"⚠️ <i>This message auto-deletes in 2 minutes. Save it now!</i>"
    )


async def send_theatre_file(client, user_id, entry, reply_to=None):
    buttons = [[
        InlineKeyboardButton("🔄 Get Again", callback_data=f"tget_{entry['file_id']}")
    ]]
    kwargs = dict(
        chat_id=user_id,
        file_id=entry['file_id'],
        caption=build_caption(entry['file_name'], entry['file_size']),
        reply_markup=InlineKeyboardMarkup(buttons),
    )
    if reply_to:
        kwargs['reply_to_message_id'] = reply_to
    try:
        sent = await client.send_cached_media(**kwargs)
    except FloodWait as e:
        await asyncio.sleep(e.value)
        try:
            kwargs.pop('reply_to_message_id', None)
            sent = await client.send_cached_media(**kwargs)
        except Exception:
            return
    except (UserIsBlocked, PeerIdInvalid):
        return
    except Exception as e:
        logger.exception(f"Send error: {e}")
        return
    await asyncio.sleep(120)
    try:
        await sent.delete()
    except Exception:
        pass


# ============== HANDLERS ==============

async def theatre_start_handler(client, message):
    if len(message.command) >= 2:
        param = message.command[1]
        if param.startswith("theatre_"):
            file_id = param[len("theatre_"):]
            entry = await get_theatre_by_file_id(file_id)
            if not entry:
                await message.reply(
                    "❌ <b>Theatre print not found or already removed.</b>",
                    quote=True
                )
                return
            await send_theatre_file(client, message.from_user.id, entry, reply_to=message.id)
            return

    total = await count_entries()
    await message.reply(
        f"<b>🎬 Welcome to Theatre Print Bot</b>\n\n"
        f"📊 <b>Movies in database:</b> <code>{total}</code>\n\n"
        f"This bot only sends <b>theatre prints (CAM)</b>.\n"
        f"Get links by searching in the main bot.",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("📢 Main Channel", url="https://t.me/Zorobotz")
        ]]),
        quote=True
    )


async def theatre_channel_handler(client, message):
    if message.chat.id != THEATRE_CHANNEL:
        return
    if not message.media:
        return

    media = None
    for mt in ("video", "document", "audio"):
        if getattr(message, mt, None):
            media = getattr(message, mt)
            break
    if not media:
        return

    file_id = media.file_id
    file_name = getattr(media, 'file_name', None) or (message.caption or f"file_{message.id}")
    file_size = get_media_size(media)

    if not file_name:
        return

    movie, year = extract_movie_info(file_name)
    if not movie or len(movie) < 3:
        logger.warning(f"[Theatre] Skip - no movie name: {file_name}")
        return

    if await is_movie_registered(movie, year):
        logger.info(f"[Theatre] Already saved: {movie} ({year})")
        return

    query = f"{movie} {year}".strip()
    ott_found, _ = await check_ott_exists_in_main(query)
    if ott_found:
        logger.info(f"[Theatre] OTT exists, skip: {movie} ({year})")
        return

    saved = await save_theatre_print(file_id, file_name, file_size, movie, year)
    if saved:
        logger.info(f"[Theatre] 💾 Saved: {movie} ({year}) - {file_name}")


async def check_ott_handler(client, message):
    if len(message.command) < 2:
        await message.reply(
            "<b>Usage:</b> <code>/checkott &lt;movie name&gt;</code>\n\n"
            "Example: <code>/checkott Jailer 2</code>"
        )
        return
    query = message.text.split(None, 1)[1].strip()
    found, files = await check_ott_exists_in_main(query)
    if found:
        text = f"✅ <b>OTT available:</b> <code>{sanitize(query)}</code>\n\n"
        for f in files[:5]:
            text += f"📄 <code>{sanitize(f.get('file_name', ''))}</code>\n"
        if len(files) > 5:
            text += f"\n<i>...and {len(files) - 5} more</i>"
    else:
        text = f"❌ <b>No OTT file:</b> <code>{sanitize(query)}</code>\n\nOnly CAM or not released."
    in_theatre = await is_movie_registered(query)
    text += f"\n\n🗂️ <b>In theatre DB:</b> {'Yes' if in_theatre else 'No'}"
    await message.reply(text, quote=True)


async def check_all_handler(client, message):
    entries = await get_all_theatre_prints()
    if not entries:
        await message.reply("📭 <b>Theatre DB is empty.</b>")
        return
    now = datetime.now()
    text = f"<b>📊 Theatre DB ({len(entries)} entries)</b>\n\n"
    for i, e in enumerate(entries[:50], 1):
        added = e.get('added', now)
        days = (now - added).days if isinstance(added, datetime) else "?"
        status = "⏰ STALE" if isinstance(days, int) and days >= 45 else f"{days}d"
        text += f"{i}. <b>{sanitize(e.get('movie','?'))}</b> ({e.get('year','')}) — {status}\n"
    if len(entries) > 50:
        text += f"\n<i>...and {len(entries) - 50} more</i>"
    await message.reply(text, quote=True)


async def theatre_stats_handler(client, message):
    total = await count_entries()
    movies = await get_all_movies()
    stale = await get_stale_entries(45)
    await message.reply(
        f"<b>📊 Theatre DB Stats</b>\n\n"
        f"📁 Entries: <code>{total}</code>\n"
        f"🎬 Unique movies: <code>{len(movies)}</code>\n"
        f"⏰ Stale (45+ days): <code>{len(stale)}</code>",
        quote=True
    )


async def get_again_handler(client, query):
    file_id = query.data[len("tget_"):]
    entry = await get_theatre_by_file_id(file_id)
    if not entry:
        await query.answer("❌ Not available anymore.", show_alert=True)
        return
    await query.answer("📤 Sending...")
    await send_theatre_file(client, query.from_user.id, entry)


# ============== DAILY SCAN ==============

async def run_ott_scan():
    entries = await get_all_theatre_prints()
    if not entries:
        return
    logger.info(f"[Theatre] 🔍 OTT scan: {len(entries)} entries")
    removed = 0
    for entry in entries:
        movie = entry.get('movie', '')
        year = entry.get('year', '')
        if not movie:
            continue
        q = f"{movie} {year}".strip()
        found, _ = await check_ott_exists_in_main(q)
        if found:
            await remove_theatre_print(entry['file_id'])
            removed += 1
            for admin in ADMINS:
                try:
                    await TheatreBot.send_message(
                        admin,
                        f"✅ <b>OTT arrived!</b>\n\n"
                        f"🎬 {sanitize(movie)} ({year})\n"
                        f"🗑️ Theatre print removed."
                    )
                except Exception:
                    pass
    logger.info(f"[Theatre] ✅ OTT scan done. Removed {removed}.")


async def run_stale_check():
    stale = await get_stale_entries(45)
    if not stale:
        return
    logger.info(f"[Theatre] ⚠️ {len(stale)} stale entries")
    for entry in stale:
        for admin in ADMINS:
            try:
                added = entry.get('added', '?')
                if isinstance(added, datetime):
                    added = added.strftime("%Y-%m-%d")
                await TheatreBot.send_message(
                    admin,
                    f"⏰ <b>Stale (45+ days)</b>\n\n"
                    f"📄 {sanitize(entry.get('file_name','?'))}\n"
                    f"🎬 {sanitize(entry.get('movie','?'))} ({entry.get('year','')})\n"
                    f"📅 Added: {added}"
                )
            except Exception:
                pass
        await mark_stale_alerted(entry['file_id'])


async def daily_scan_task():
    await asyncio.sleep(60)
    while True:
        try:
            await run_ott_scan()
            await run_stale_check()
        except Exception as e:
            logger.exception(f"[Theatre] Scan error: {e}")
        await asyncio.sleep(86400)


# ============== STARTUP ==============

TheatreBot = None
if SECOND_BOT_TOKEN:
    TheatreBot = Client(
        "TheatreBot",
        api_id=API_ID,
        api_hash=API_HASH,
        bot_token=SECOND_BOT_TOKEN,
    )

    async def _start_theatre_bot():
        try:
            await TheatreBot.start()
            TheatreBot.add_handler(MessageHandler(
                theatre_start_handler, filters.private & filters.command("start")
            ))
            TheatreBot.add_handler(MessageHandler(
                theatre_channel_handler, filters.channel & filters.incoming
            ))
            TheatreBot.add_handler(MessageHandler(
                check_ott_handler, filters.private & filters.command("checkott") & filters.user(ADMINS)
            ))
            TheatreBot.add_handler(MessageHandler(
                check_all_handler, filters.private & filters.command("checkottall") & filters.user(ADMINS)
            ))
            TheatreBot.add_handler(MessageHandler(
                theatre_stats_handler, filters.private & filters.command("theatrestats") & filters.user(ADMINS)
            ))
            TheatreBot.add_handler(CallbackQueryHandler(
                get_again_handler, filters.regex(r"^tget_")
            ))
            me = await TheatreBot.get_me()
            logger.info(f"[Theatre] ✅ Started as @{me.username}")
            asyncio.create_task(daily_scan_task())
        except Exception as e:
            logger.exception(f"[Theatre] ❌ Start failed: {e}")

    try:
        _loop = asyncio.get_event_loop()
        if _loop.is_running():
            _loop.create_task(_start_theatre_bot())
        else:
            logger.warning("[Theatre] No running loop at import time")
    except Exception as e:
        logger.exception(f"[Theatre] Schedule error: {e}")
else:
    logger.warning("[Theatre] SECOND_BOT_TOKEN not set — bot not started")
