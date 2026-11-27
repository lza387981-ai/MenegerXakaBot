import asyncio
import logging
import os
import re
import sqlite3
import time

from dotenv import load_dotenv
load_dotenv()

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.types import Message, ChatPermissions
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "8456114247"))
DB_PATH = os.getenv("DB_PATH", "xakamanager.sqlite3")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Set BOT_TOKEN in the hosting Variables.")

logging.basicConfig(level=logging.INFO)
dp = Dispatcher()
db = sqlite3.connect(DB_PATH)
db.execute("""CREATE TABLE IF NOT EXISTS warnings (
    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    count INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat_id, user_id)
)""")
db.commit()

DURATION = re.compile(r"^(\d+)(s|sec|min|m|h|d|w)$", re.I)
UNITS = {"s": 1, "sec": 1, "m": 60, "min": 60, "h": 3600, "d": 86400, "w": 604800}

def seconds(value):
    match = DURATION.fullmatch(value)
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2).lower()
    total = amount * UNITS[unit]
    return total if amount > 0 and total <= 366 * 86400 else None

def group_chat(message):
    return message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP)

async def allowed(message):
    if not message.from_user or message.from_user.id != OWNER_ID:
        await message.reply("⛔ Эта команда доступна только владельцу бота.")
        return False
    if not group_chat(message):
        await message.reply("Эту команду нужно использовать в группе.")
        return False
    return True

async def bot_is_admin(message):
    try:
        me = await message.bot.get_me()
        member = await message.bot.get_chat_member(message.chat.id, me.id)
        if member.status not in ("administrator", "creator"):
            await message.reply("⚠️ Выдай боту права администратора.")
            return False
        return True
    except (TelegramBadRequest, TelegramForbiddenError):
        await message.reply("⚠️ Не удалось проверить права бота. Проверь его членство и права.")
        return False

def target(message):
    # First use the normal same-chat reply.
    replied = message.reply_to_message
    if replied is not None:
        if replied.from_user is None:
            logging.warning(
                "Reply has no from_user: chat_id=%s reply_message_id=%s sender_chat=%s",
                message.chat.id,
                replied.message_id,
                replied.sender_chat.id if replied.sender_chat else None,
            )
            return None
        return replied.from_user

    # Some Telegram clients send an external_reply + quote instead of
    # reply_to_message. Use it only when Telegram identifies a real user.
    external = getattr(message, "external_reply", None)
    origin = getattr(external, "origin", None) if external else None
    external_user = getattr(origin, "sender_user", None) if origin else None
    if external_user is not None:
        logging.info(
            "Using external reply sender: chat_id=%s message_id=%s user_id=%s",
            message.chat.id, message.message_id, external_user.id
        )
        return external_user

    logging.warning(
        "Moderation command without resolvable reply: chat_id=%s message_id=%s "
        "external_reply=%s origin_type=%s quote=%s",
        message.chat.id, message.message_id, bool(external),
        type(origin).__name__ if origin else None,
        bool(getattr(message, "quote", None)),
    )
    return None

def target_help(message):
    replied = message.reply_to_message
    if replied is None:
        external = getattr(message, "external_reply", None)
        origin = getattr(external, "origin", None) if external else None
        external_user = getattr(origin, "sender_user", None) if origin else None
        quote = getattr(message, "quote", None)
        return (
            "Telegram прислал внешнюю цитату, но не передал отправителя как обычного пользователя. "
            f"Тип источника: {type(origin).__name__ if origin else 'неизвестен'}; "
            f"ID отправителя: {external_user.id if external_user else 'не передан'}; "
            f"quote: {'есть' if quote else 'нет'}. "
            "Если источник — канал, анонимный администратор или скрытый отправитель, "
            "бот не сможет определить личный аккаунт."
        )
    if replied.from_user is None:
        return (
            "В сообщении, на которое ты ответил, нет обычного пользователя "
            "(возможно, это анонимный администратор или сообщение канала). "
            "Такого отправителя нельзя замутить."
        )
    return "Не удалось определить участника. Попробуй ответить на его обычное текстовое сообщение."

async def report_error(message, exc):
    await message.reply(f"Не удалось выполнить действие: {exc}")

@dp.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "🛡️ <b>XakaManager запущен!</b>\n"
        "Добавь меня в группу и выдай права администратора.\n"
        "Команды модерации доступны только владельцу.",
        parse_mode="HTML"
    )

@dp.message(Command("help"))
async def help_command(message: Message):
    await message.reply(
        "<b>XakaManager — команды</b>\n\n"
        "/mute 1min — ответом на сообщение участника\n"
        "/unmute — ответом на сообщение\n"
        "/ban — ответом на сообщение\n"
        "/unban 123456789 — по числовому ID\n"
        "/kick — ответом на сообщение\n"
        "/warn — ответом на сообщение\n"
        "/warnings — ответом на сообщение\n"
        "/clear — удалить команду и сообщение, на которое ответили\n\n"
        "Длительность мута: 30s, 1min, 1h, 1d, 1w.",
        parse_mode="HTML"
    )

@dp.message(Command("mute"))
async def mute(message: Message):
    if not await allowed(message) or not await bot_is_admin(message):
        return
    args = (message.text or "").split()
    duration = seconds(args[1]) if len(args) > 1 else None
    user = target(message)
    if duration is None:
        await message.reply("Использование: ответь на сообщение командой /mute 1min")
        return
    if not user:
        await message.reply(target_help(message))
        return
    if user.id == OWNER_ID:
        await message.reply("Нельзя ограничить владельца бота.")
        return
    try:
        await message.bot.restrict_chat_member(
            message.chat.id, user.id,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=int(time.time()) + duration
        )
        await message.reply(f"🔇 {user.full_name} получил мут на {args[1]}.")
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        await report_error(message, exc)

@dp.message(Command("unmute"))
async def unmute(message: Message):
    if not await allowed(message) or not await bot_is_admin(message):
        return
    user = target(message)
    if not user:
        await message.reply(target_help(message))
        return
    try:
        await message.bot.restrict_chat_member(
            message.chat.id, user.id,
            permissions=ChatPermissions(
                can_send_messages=True, can_send_audios=True, can_send_documents=True,
                can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
                can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True,
                can_add_web_page_previews=True
            )
        )
        await message.reply(f"🔊 Ограничения сняты с {user.full_name}.")
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        await report_error(message, exc)

@dp.message(Command("ban"))
async def ban(message: Message):
    if not await allowed(message) or not await bot_is_admin(message):
        return
    user = target(message)
    if not user:
        await message.reply(target_help(message))
        return
    if user.id == OWNER_ID:
        await message.reply("Нельзя заблокировать владельца бота.")
        return
    try:
        await message.bot.ban_chat_member(message.chat.id, user.id)
        await message.reply(f"⛔ {user.full_name} заблокирован.")
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        await report_error(message, exc)

@dp.message(Command("unban"))
async def unban(message: Message):
    if not await allowed(message) or not await bot_is_admin(message):
        return
    args = (message.text or "").split()
    if len(args) < 2 or not args[1].isdigit():
        await message.reply("Использование: /unban 123456789")
        return
    try:
        await message.bot.unban_chat_member(message.chat.id, int(args[1]), only_if_banned=True)
        await message.reply("✅ Блокировка снята.")
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        await report_error(message, exc)

@dp.message(Command("kick"))
async def kick(message: Message):
    if not await allowed(message) or not await bot_is_admin(message):
        return
    user = target(message)
    if not user:
        await message.reply(target_help(message))
        return
    if user.id == OWNER_ID:
        await message.reply("Нельзя удалить владельца бота.")
        return
    try:
        await message.bot.ban_chat_member(message.chat.id, user.id)
        await message.bot.unban_chat_member(message.chat.id, user.id, only_if_banned=True)
        await message.reply(f"👢 {user.full_name} удалён из группы.")
    except (TelegramBadRequest, TelegramForbiddenError) as exc:
        await report_error(message, exc)

@dp.message(Command("warn"))
async def warn(message: Message):
    if not await allowed(message):
        return
    user = target(message)
    if not user:
        await message.reply(target_help(message))
        return
    row = db.execute("SELECT count FROM warnings WHERE chat_id=? AND user_id=?",
                     (message.chat.id, user.id)).fetchone()
    count = (row[0] if row else 0) + 1
    db.execute("""INSERT INTO warnings(chat_id,user_id,count) VALUES(?,?,?)
                  ON CONFLICT(chat_id,user_id) DO UPDATE SET count=excluded.count""",
               (message.chat.id, user.id, count))
    db.commit()
    await message.reply(f"⚠️ {user.full_name}: предупреждение №{count}.")

@dp.message(Command("warnings"))
async def warnings(message: Message):
    if not await allowed(message):
        return
    user = target(message)
    if not user:
        await message.reply(target_help(message))
        return
    row = db.execute("SELECT count FROM warnings WHERE chat_id=? AND user_id=?",
                     (message.chat.id, user.id)).fetchone()
    await message.reply(f"📋 У {user.full_name} предупреждений: {row[0] if row else 0}.")

@dp.message(Command("clear"))
async def clear(message: Message):
    if not await allowed(message) or not await bot_is_admin(message):
        return
    ids = [message.message_id]
    if message.reply_to_message:
        ids.append(message.reply_to_message.message_id)
    deleted = 0
    for message_id in ids:
        try:
            await message.bot.delete_message(message.chat.id, message_id)
            deleted += 1
        except (TelegramBadRequest, TelegramForbiddenError):
            pass
    await message.answer(
        f"🧹 Удалено: {deleted}. Telegram Bot API не позволяет боту получать произвольную историю чата; "
        "эта команда удаляет только команду и сообщение, на которое был дан ответ."
    )

async def main():
    bot = Bot(TOKEN)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
