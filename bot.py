import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from aiogram import Bot, Dispatcher
from aiogram.types import (
    Message,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
    Update,
)

load_dotenv()

# =========================
# SETTINGS
# =========================

TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is not set")

ADMIN_ID = 6755423430
CHANNEL_ID = -1004335535216

COUNTER_FILE = "counter.txt"

RENDER_URL = os.getenv("RENDER_URL")

if not RENDER_URL:
    raise RuntimeError("RENDER_URL is not set")


# =========================
# BOT
# =========================

bot = Bot(token=TOKEN)
dp = Dispatcher()


# =========================
# COUNTER
# =========================

def get_next_number():
    try:
        with open(COUNTER_FILE, "r", encoding="utf-8") as file:
            number = int(file.read().strip())
    except (FileNotFoundError, ValueError):
        number = 1

    with open(COUNTER_FILE, "w", encoding="utf-8") as file:
        file.write(str(number + 1))

    return number


def set_counter(number):
    with open(COUNTER_FILE, "w", encoding="utf-8") as file:
        file.write(str(number))


# =========================
# MODERATION KEYBOARD
# =========================

def moderation_keyboard(
    message_type,
    chat_id,
    message_id
):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Publish",
                    callback_data=(
                        f"publish|{message_type}|"
                        f"{chat_id}|{message_id}"
                    )
                ),
                InlineKeyboardButton(
                    text="❌ Reject",
                    callback_data=(
                        f"reject|{message_type}|"
                        f"{chat_id}|{message_id}"
                    )
                ),
            ]
        ]
    )


# =========================
# MESSAGE HANDLER
# =========================

@dp.message()
async def handle_message(message: Message):

    # =========================
    # /setcounter
    # =========================

    if message.from_user and message.from_user.id == ADMIN_ID:
        if message.text and message.text.startswith("/setcounter"):

            parts = message.text.split()

            if len(parts) != 2:
                await message.answer(
                    "❌ Usage:\n"
                    "/setcounter 122"
                )
                return

            try:
                new_number = int(parts[1])

                if new_number < 1:
                    raise ValueError

            except ValueError:
                await message.answer(
                    "❌ Please enter a positive whole number.\n\n"
                    "Example:\n"
                    "/setcounter 122"
                )
                return

            set_counter(new_number)

            await message.answer(
                f"✅ Counter updated.\n\n"
                f"The next published message will be #{new_number:03d}."
            )

            return

    # =========================
    # TEXT
    # =========================

    if message.text:

        await bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                "📝 <b>New text message</b>\n\n"
                f"{message.text}"
            ),
            parse_mode="HTML",
            reply_markup=moderation_keyboard(
                message_type="text",
                chat_id=message.chat.id,
                message_id=message.message_id,
            ),
        )

        await message.answer(
            "✅ Your message has been received and is waiting for moderation."
        )

        return

    # =========================
    # MEDIA / FILE / VOICE ETC.
    # =========================

    await message.forward(
        chat_id=ADMIN_ID
    )

    await bot.send_message(
        chat_id=ADMIN_ID,
        text=(
            "📎 <b>New media message</b>\n\n"
            "The message above is waiting for moderation."
        ),
        parse_mode="HTML",
        reply_markup=moderation_keyboard(
            message_type="media",
            chat_id=message.chat.id,
            message_id=message.message_id,
        ),
    )

    await message.answer(
        "✅ Your message has been received and is waiting for moderation."
    )


# =========================
# MODERATION BUTTONS
# =========================

@dp.callback_query()
async def handle_callback(callback: CallbackQuery):

    if not callback.data:
        return

    parts = callback.data.split("|")

    if len(parts) != 4:
        await callback.answer(
            "This moderation message is invalid.",
            show_alert=True
        )
        return

    action = parts[0]
    message_type = parts[1]

    try:
        original_chat_id = int(parts[2])
        original_message_id = int(parts[3])

    except ValueError:
        await callback.answer(
            "This moderation message is invalid.",
            show_alert=True
        )
        return

    # =========================
    # PUBLISH
    # =========================

    if action == "publish":

        # Number is assigned NOW,
        # at publication time.
        number = get_next_number()

        if message_type == "text":

            prefix = "📝 New text message\n\n"

            moderation_text = callback.message.text or ""

            if moderation_text.startswith(prefix):
                original_text = moderation_text[len(prefix):]
            else:
                original_text = moderation_text

            await bot.send_message(
                chat_id=CHANNEL_ID,
                text=(
                    f"#{number:03d}\n\n"
                    f"{original_text}"
                )
            )

        elif message_type == "media":

            # First publish the number
            await bot.send_message(
                chat_id=CHANNEL_ID,
                text=f"#{number:03d}"
            )

            # Then publish the original media
            await bot.forward_message(
                chat_id=CHANNEL_ID,
                from_chat_id=original_chat_id,
                message_id=original_message_id,
            )

        await callback.message.edit_reply_markup(
            reply_markup=None
        )

        await callback.message.answer(
            f"✅ Published as #{number:03d}."
        )

        await callback.answer(
            f"Published as #{number:03d}!"
        )

    # =========================
    # REJECT
    # =========================

    elif action == "reject":

        await callback.message.edit_reply_markup(
            reply_markup=None
        )

        await callback.message.answer(
            "❌ Rejected."
        )

        await callback.answer(
            "Rejected!"
        )


# =========================
# RENDER WEBHOOK
# =========================

WEBHOOK_PATH = "/webhook"


@asynccontextmanager
async def lifespan(app: FastAPI):

    webhook_url = f"{RENDER_URL}{WEBHOOK_PATH}"

    await bot.set_webhook(
        url=webhook_url
    )

    print(f"Webhook set: {webhook_url}")

    yield

    await bot.session.close()


app = FastAPI(
    lifespan=lifespan
)


# =========================
# HEALTH CHECK
# =========================

@app.get("/")
async def root():
    return {
        "status": "ok",
        "message": "Telegram moderation bot is running"
    }


# =========================
# TELEGRAM WEBHOOK
# =========================

@app.post(WEBHOOK_PATH)
async def telegram_webhook(request: Request):

    data = await request.json()

    update = Update.model_validate(
        data,
        context={"bot": bot}
    )

    await dp.feed_update(
        bot,
        update
    )

    return {
        "ok": True
    }