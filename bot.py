import os
import html
import time
import asyncio
import logging
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException
from aiogram import Bot, Dispatcher
from aiogram.types import (
    Message,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
    Update,
)
from aiogram.exceptions import TelegramAPIError


load_dotenv()


# =========================================================
# LOGGING
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(__name__)


# =========================================================
# SETTINGS
# =========================================================

TOKEN = os.getenv("BOT_TOKEN")
RENDER_URL = os.getenv("RENDER_URL")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is not set")

if not RENDER_URL:
    raise RuntimeError("RENDER_URL is not set")

if not WEBHOOK_SECRET:
    raise RuntimeError("WEBHOOK_SECRET is not set")


ADMIN_ID = 6755423430
CHANNEL_ID = -1004335535216

COUNTER_FILE = "counter.txt"


# =========================================================
# BOT
# =========================================================

bot = Bot(token=TOKEN)
dp = Dispatcher()


# =========================================================
# RATE LIMITING
# =========================================================

# Maximum number of messages a user may send
# during RATE_LIMIT_WINDOW seconds.
RATE_LIMIT_COUNT = 10
RATE_LIMIT_WINDOW = 60

user_message_times = defaultdict(deque)


def is_rate_limited(user_id: int) -> bool:

    now = time.monotonic()

    timestamps = user_message_times[user_id]

    # Remove timestamps older than the rate-limit window.
    while timestamps and now - timestamps[0] > RATE_LIMIT_WINDOW:
        timestamps.popleft()

    if len(timestamps) >= RATE_LIMIT_COUNT:
        return True

    timestamps.append(now)

    return False


# =========================================================
# COUNTER
# =========================================================

# Prevent two Publish clicks from obtaining
# the same number at the same time.
counter_lock = asyncio.Lock()


def read_and_increment_counter():

    try:
        with open(COUNTER_FILE, "r", encoding="utf-8") as file:
            number = int(file.read().strip())

    except (FileNotFoundError, ValueError):
        number = 1

    with open(COUNTER_FILE, "w", encoding="utf-8") as file:
        file.write(str(number + 1))

    return number


async def get_next_number():

    async with counter_lock:
        return read_and_increment_counter()


def set_counter(number):

    with open(COUNTER_FILE, "w", encoding="utf-8") as file:
        file.write(str(number))


# =========================================================
# MODERATION KEYBOARD
# =========================================================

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


# =========================================================
# MESSAGE HANDLER
# =========================================================

@dp.message()
async def handle_message(message: Message):

    # -----------------------------------------------------
    # IGNORE /start
    # -----------------------------------------------------

    if message.text:

        command = message.text.strip().split()[0].lower()

        if command in (
            "/start",
            f"/start@{(await bot.get_me()).username.lower()}"
        ):
            await message.answer(
                "👋 <b>Welcome!</b>\n\n"
                "You can use this bot to submit messages for publication.\n\n"
                "📌 <b>Please follow the rules:</b>\n\n"
                "• Be mindful and respectful.\n"
                "• Do not submit misinformation, spam, scams, or abusive language.\n"
                "• Send your message only once and be patient.\n\n"
                "✅ If your message complies with the rules, it will be published.",
                parse_mode="HTML"
            )
            return


    # -----------------------------------------------------
    # ADMIN COMMAND: /setcounter
    # -----------------------------------------------------

    if (
        message.from_user
        and message.from_user.id == ADMIN_ID
        and message.text
        and message.text.startswith("/setcounter")
    ):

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
            f"The next published message will be "
            f"#{new_number:03d}."
        )

        return


    # -----------------------------------------------------
    # RATE LIMIT
    # -----------------------------------------------------

    if message.from_user:

        user_id = message.from_user.id

        # Do not rate-limit the admin.
        if user_id != ADMIN_ID:

            if is_rate_limited(user_id):

                await message.answer(
                    "⚠️ You are sending messages too quickly.\n\n"
                    "Please wait a little before sending more."
                )

                return


    # -----------------------------------------------------
    # TEXT MESSAGE
    # -----------------------------------------------------

    if message.text:

        # Escape user text so HTML tags sent by a user
        # cannot interfere with Telegram formatting.
        safe_text = html.escape(message.text)

        try:

            await bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    "📝 <b>New text message</b>\n\n"
                    f"{safe_text}"
                ),
                parse_mode="HTML",
                reply_markup=moderation_keyboard(
                    message_type="text",
                    chat_id=message.chat.id,
                    message_id=message.message_id,
                ),
            )

            await message.answer(
                "✅ Your message has been received "
                "and is waiting for moderation."
            )

        except TelegramAPIError:

            logger.exception(
                "Failed to process text message from user %s",
                message.from_user.id if message.from_user else "unknown"
            )

            try:
                await message.answer(
                    "❌ Something went wrong while submitting "
                    "your message. Please try again."
                )
            except TelegramAPIError:
                pass

        return


    # -----------------------------------------------------
    # MEDIA / FILE / VOICE / ETC.
    # -----------------------------------------------------

    try:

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
            "✅ Your message has been received "
            "and is waiting for moderation."
        )

    except TelegramAPIError:

        logger.exception(
            "Failed to process media message from user %s",
            message.from_user.id if message.from_user else "unknown"
        )

        try:
            await message.answer(
                "❌ Something went wrong while submitting "
                "your message. Please try again."
            )
        except TelegramAPIError:
            pass


# =========================================================
# MODERATION BUTTONS
# =========================================================

@dp.callback_query()
async def handle_callback(callback: CallbackQuery):

    # -----------------------------------------------------
    # ONLY ADMIN MAY USE THE BUTTONS
    # -----------------------------------------------------

    if (
        not callback.from_user
        or callback.from_user.id != ADMIN_ID
    ):

        await callback.answer(
            "You are not allowed to perform this action.",
            show_alert=True
        )

        return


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


    # =====================================================
    # PUBLISH
    # =====================================================

    if action == "publish":

        # Answer quickly so Telegram knows the callback
        # was received.
        await callback.answer(
            "Publishing..."
        )

        try:

            # Remove the buttons FIRST.
            # This prevents accidental double clicks.
            await callback.message.edit_reply_markup(
                reply_markup=None
            )


            # Number is assigned only now.
            number = await get_next_number()


            # -------------------------------------------------
            # TEXT
            # -------------------------------------------------

            if message_type == "text":

                prefix = "📝 New text message\n\n"

                moderation_text = (
                    callback.message.text or ""
                )

                if moderation_text.startswith(prefix):

                    original_text = moderation_text[
                        len(prefix):
                    ]

                else:

                    original_text = moderation_text


                await bot.send_message(
                    chat_id=CHANNEL_ID,
                    text=(
                        f"#{number:03d}\n\n"
                        f"{original_text}"
                    )
                )


            # -------------------------------------------------
            # MEDIA
            # -------------------------------------------------

            elif message_type == "media":

                await bot.send_message(
                    chat_id=CHANNEL_ID,
                    text=f"#{number:03d}"
                )

                await bot.forward_message(
                    chat_id=CHANNEL_ID,
                    from_chat_id=original_chat_id,
                    message_id=original_message_id,
                )


            await callback.message.answer(
                f"✅ Published as #{number:03d}."
            )


        except TelegramAPIError:

            logger.exception(
                "Failed to publish moderation message"
            )

            await callback.message.answer(
                "❌ Publishing failed.\n\n"
                "Check the Render logs."
            )


    # =====================================================
    # REJECT
    # =====================================================

    elif action == "reject":

        try:

            await callback.message.edit_reply_markup(
                reply_markup=None
            )

            await callback.message.answer(
                "❌ Rejected."
            )

            await callback.answer(
                "Rejected!"
            )

        except TelegramAPIError:

            logger.exception(
                "Failed to reject moderation message"
            )


# =========================================================
# RENDER WEBHOOK
# =========================================================

WEBHOOK_PATH = "/webhook"


@asynccontextmanager
async def lifespan(app: FastAPI):

    webhook_url = (
        f"{RENDER_URL.rstrip('/')}"
        f"{WEBHOOK_PATH}"
    )

    await bot.set_webhook(
        url=webhook_url,
        secret_token=WEBHOOK_SECRET
    )

    logger.info(
        "Webhook set: %s",
        webhook_url
    )

    yield

    # Do NOT delete the webhook when Render shuts down.
    await bot.session.close()


app = FastAPI(
    lifespan=lifespan
)


# =========================================================
# HEALTH CHECK
# =========================================================

@app.get("/")
async def root():

    return {
        "status": "ok",
        "message": "Telegram moderation bot is running"
    }


# =========================================================
# TELEGRAM WEBHOOK
# =========================================================

@app.post(WEBHOOK_PATH)
async def telegram_webhook(request: Request):

    # Telegram sends this header when WEBHOOK_SECRET
    # was configured through setWebhook().
    received_secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token"
    )

    if received_secret != WEBHOOK_SECRET:

        logger.warning(
            "Rejected request with invalid webhook secret"
        )

        raise HTTPException(
            status_code=403,
            detail="Forbidden"
        )


    try:

        data = await request.json()

        update = Update.model_validate(
            data,
            context={"bot": bot}
        )

        await dp.feed_update(
            bot,
            update
        )

    except Exception:

        logger.exception(
            "Error while processing Telegram update"
        )

        raise


    return {
        "ok": True
    }