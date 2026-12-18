import os
import html
import time
import hmac
import asyncio
import logging

from collections import defaultdict, deque
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException
from openai import AsyncOpenAI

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
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is not set")

if not RENDER_URL:
    raise RuntimeError("RENDER_URL is not set")

if not WEBHOOK_SECRET:
    raise RuntimeError("WEBHOOK_SECRET is not set")

if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY is not set")


ADMIN_ID = 6755423430

CHANNEL_ID = "@turinanonym"

COUNTER_FILE = "counter.txt"


# =========================================================
# BOT AND AI CLIENT
# =========================================================

bot = Bot(token=TOKEN)
dp = Dispatcher()

ai_client = AsyncOpenAI(
    api_key=OPENAI_API_KEY,
    timeout=8.0,
    max_retries=0
)


# =========================================================
# AI CONTENT MODERATION
# =========================================================

async def moderate_text(text):

    try:

        response = await ai_client.moderations.create(
            model="omni-moderation-latest",
            input=text
        )

        result = response.results[0]

        if result.flagged:
            return "flagged"

        return "normal"

    except Exception:

        logger.warning("AI moderation unavailable")

        return "unavailable"


# =========================================================
# RATE LIMITING
# =========================================================

RATE_LIMIT_COUNT = 10
RATE_LIMIT_WINDOW = 60

user_message_times = defaultdict(deque)


def is_rate_limited(user_id: int) -> bool:

    now = time.monotonic()

    timestamps = user_message_times[user_id]

    while (
        timestamps
        and now - timestamps[0] > RATE_LIMIT_WINDOW
    ):
        timestamps.popleft()

    if len(timestamps) >= RATE_LIMIT_COUNT:
        return True

    timestamps.append(now)

    return False


# =========================================================
# COUNTER
# =========================================================

publication_lock = asyncio.Lock()


def get_current_number():

    try:

        with open(
            COUNTER_FILE,
            "r",
            encoding="utf-8"
        ) as file:

            return int(file.read().strip())

    except (FileNotFoundError, ValueError):

        return 1


def set_counter(number):

    temporary_file = COUNTER_FILE + ".tmp"

    with open(
        temporary_file,
        "w",
        encoding="utf-8"
    ) as file:

        file.write(str(number))

    os.replace(temporary_file, COUNTER_FILE)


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

        parts = message.text.strip().split()

        if parts:

            command = parts[0].split("@")[0].lower()

            if command == "/start":
                return


    # -----------------------------------------------------
    # ADMIN COMMAND: /setcounter
    # -----------------------------------------------------

    if (
        message.from_user
        and message.from_user.id == ADMIN_ID
        and message.text
        and message.text.split()[0] == "/setcounter"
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

        async with publication_lock:

            set_counter(new_number)

        await message.answer(
            f"✅ Counter updated.\n\n"
            f"The next published message will be "
            f"#{new_number:03d}."
        )

        return


    # -----------------------------------------------------
    # RATE LIMITING
    # -----------------------------------------------------

    if message.from_user:

        user_id = message.from_user.id

        if user_id != ADMIN_ID:

            if is_rate_limited(user_id):

                await message.answer(
                    "⚠️ You are sending messages too quickly.\n\n"
                    "Please wait a little before sending more."
                )

                return


    # -----------------------------------------------------
    # TEXT MESSAGE + AI MODERATION
    # -----------------------------------------------------

    if message.text:

        safe_text = html.escape(message.text)

        moderation_status = await moderate_text(
            message.text
        )

        # Potentially inappropriate message
        if moderation_status == "flagged":

            header = (
                "⚠️ <b>AI-flagged text message</b>\n"
                "Potentially inappropriate content."
            )

            safe_text = (
                f"<tg-spoiler>"
                f"{safe_text}"
                f"</tg-spoiler>"
            )

        # AI unavailable: hide content as a precaution
        elif moderation_status == "unavailable":

            header = (
                "⚠️ <b>AI check unavailable</b>\n"
                "Please review carefully."
            )

            safe_text = (
                f"<tg-spoiler>"
                f"{safe_text}"
                f"</tg-spoiler>"
            )

        # Normal message
        else:

            header = "📝 <b>New text message</b>"


        try:

            await bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"{header}\n\n"
                    f"{safe_text}"
                ),
                parse_mode="HTML",
                reply_markup=moderation_keyboard(
                    message_type="text",
                    chat_id=message.chat.id,
                    message_id=message.message_id,
                ),
            )

        except TelegramAPIError:

            logger.exception(
                "Failed to submit text for moderation"
            )

            await message.answer(
                "❌ Something went wrong while submitting "
                "your message. Please try again."
            )

            return

        try:

            await message.answer(
                "✅ Your message has been received "
                "and is waiting for moderation."
            )

        except TelegramAPIError:

            logger.warning(
                "Could not deliver user confirmation"
            )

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
                "The message above is waiting for moderation.\n"
                "AI media screening is not available."
            ),
            parse_mode="HTML",
            reply_markup=moderation_keyboard(
                message_type="media",
                chat_id=message.chat.id,
                message_id=message.message_id,
            ),
        )

    except TelegramAPIError:

        logger.exception(
            "Failed to submit media for moderation"
        )

        await message.answer(
            "❌ Something went wrong while submitting "
            "your message. Please try again."
        )

        return

    try:

        await message.answer(
            "✅ Your message has been received "
            "and is waiting for moderation."
        )

    except TelegramAPIError:

        logger.warning(
            "Could not deliver user confirmation"
        )


# =========================================================
# MODERATION BUTTONS
# =========================================================

@dp.callback_query()
async def handle_callback(callback: CallbackQuery):

    # Only admin may moderate messages.
    if callback.from_user.id != ADMIN_ID:

        await callback.answer(
            "You are not allowed to perform this action.",
            show_alert=True
        )

        return

    if (
        not callback.data
        or not isinstance(callback.message, Message)
        or callback.message.chat.id != ADMIN_ID
    ):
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

    if (
        action not in ("publish", "reject")
        or message_type not in ("text", "media")
    ):

        await callback.answer(
            "Invalid moderation action.",
            show_alert=True
        )

        return

    try:

        original_chat_id = int(parts[2])
        original_message_id = int(parts[3])

    except ValueError:

        await callback.answer(
            "This moderation message is invalid.",
            show_alert=True
        )

        return


    # -----------------------------------------------------
    # PUBLISH / REJECT LOCK
    # -----------------------------------------------------

    async with publication_lock:

        # Remove buttons before processing to reduce
        # accidental duplicate publications.

        try:

            await callback.message.edit_reply_markup(
                reply_markup=None
            )

        except TelegramAPIError:

            await callback.answer(
                "This message may already have been moderated.",
                show_alert=True
            )

            return


        # =================================================
        # REJECT
        # =================================================

        if action == "reject":

            await callback.answer("Rejected!")

            await callback.message.answer(
                "❌ Rejected."
            )

            return


        # =================================================
        # PUBLISH
        # =================================================

        await callback.answer("Publishing...")

        number = get_current_number()

        publication_started = False

        try:

            # ---------------------------------------------
            # TEXT
            # ---------------------------------------------

            if message_type == "text":

                moderation_text = (
                    callback.message.text or ""
                )

                # Remove the moderation header,
                # including any AI warning.
                original_text = moderation_text.partition(
                    "\n\n"
                )[2]

                if not original_text:
                    raise ValueError("Missing original text")

                await bot.send_message(
                    chat_id=CHANNEL_ID,
                    text=(
                        f"#{number:03d}\n\n"
                        f"{original_text}"
                    )
                )

                publication_started = True


            # ---------------------------------------------
            # MEDIA
            # ---------------------------------------------

            elif message_type == "media":

                number_message = await bot.send_message(
                    chat_id=CHANNEL_ID,
                    text=f"#{number:03d}"
                )

                publication_started = True

                try:

                    await bot.forward_message(
                        chat_id=CHANNEL_ID,
                        from_chat_id=original_chat_id,
                        message_id=original_message_id,
                    )

                except TelegramAPIError:

                    # Attempt to remove the orphaned number.
                    await bot.delete_message(
                        chat_id=CHANNEL_ID,
                        message_id=number_message.message_id
                    )

                    publication_started = False

                    raise


            # Increase counter only after publication.
            set_counter(number + 1)


        except Exception:

            logger.exception(
                "Failed to publish moderation message"
            )

            if not publication_started:

                # Restore buttons so admin can retry.
                try:

                    await callback.message.edit_reply_markup(
                        reply_markup=moderation_keyboard(
                            message_type,
                            original_chat_id,
                            original_message_id
                        )
                    )

                except TelegramAPIError:

                    logger.exception(
                        "Could not restore moderation buttons"
                    )

            await callback.message.answer(
                "❌ Publishing failed.\n\n"
                "Check the channel and Render logs "
                "before trying again."
            )

            return

        await callback.message.answer(
            f"✅ Published as #{number:03d}."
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
        secret_token=WEBHOOK_SECRET,
        allowed_updates=dp.resolve_used_update_types()
    )

    logger.info(
        "Webhook set: %s",
        webhook_url
    )

    try:

        yield

    finally:

        # Never delete the webhook on Render shutdown.
        await bot.session.close()
        await ai_client.close()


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

    received_secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token",
        ""
    )

    if not hmac.compare_digest(
        received_secret,
        WEBHOOK_SECRET
    ):

        logger.warning(
            "Rejected unauthorized webhook request"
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
            "Error processing Telegram update"
        )

        raise

    return {
        "ok": True
    }