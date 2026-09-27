import asyncio
import os

from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
)

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")

ADMIN_ID = 6755423430
CHANNEL_ID = -1004335535216

COUNTER_FILE = "counter.txt"

bot = Bot(token=TOKEN)
dp = Dispatcher()

# Сообщения, ожидающие модерации
pending_messages = {}


# =========================
# НУМЕРАЦИЯ
# =========================

def get_next_number():
    if not os.path.exists(COUNTER_FILE):
        number = 1
    else:
        with open(COUNTER_FILE, "r", encoding="utf-8") as file:
            content = file.read().strip()
            number = int(content) + 1 if content else 1

    with open(COUNTER_FILE, "w", encoding="utf-8") as file:
        file.write(str(number))

    return number


# =========================
# КНОПКИ
# =========================

def moderation_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Опубликовать",
                    callback_data="publish"
                ),
                InlineKeyboardButton(
                    text="❌ Отклонить",
                    callback_data="reject"
                ),
            ]
        ]
    )


# =========================
# ПОЛУЧЕНИЕ СООБЩЕНИЙ
# =========================

@dp.message()
async def receive_message(message: Message):

    # Игнорируем сообщения от ботов
    if message.from_user and message.from_user.is_bot:
        return

    # =========================
    # ТЕКСТ
    # =========================

    if message.text:

        number = get_next_number()

        formatted_text = (
            f"#{number:03d}\n\n"
            f"{message.text}"
        )

        # Сначала отправляем сообщение админу
        moderation_message = await bot.send_message(
            ADMIN_ID,
            f"📝 Новое сообщение на модерацию:\n\n"
            f"{formatted_text}",
            reply_markup=moderation_keyboard()
        )

        # Используем ID сообщения АДМИНУ
        # как ключ
        pending_messages[moderation_message.message_id] = {
            "type": "text",
            "content": formatted_text,
        }

        await message.answer(
            "Спасибо! Сообщение отправлено на модерацию."
        )

        return

    # =========================
    # МЕДИА
    # =========================

    forwarded_message = await bot.forward_message(
        chat_id=ADMIN_ID,
        from_chat_id=message.chat.id,
        message_id=message.message_id
    )

    # Отдельно отправляем кнопки
    moderation_message = await bot.send_message(
        ADMIN_ID,
        "⚠️ Это не текстовое сообщение.\n"
        "Оно не публикуется автоматически.",
        reply_markup=moderation_keyboard()
    )

    # Кнопки привязаны именно к moderation_message
    pending_messages[moderation_message.message_id] = {
        "type": "media",
        "original_chat_id": message.chat.id,
        "original_message_id": message.message_id,
    }

    await message.answer(
        "Сообщение отправлено на ручную модерацию."
    )


# =========================
# ОПУБЛИКОВАТЬ
# =========================

@dp.callback_query(F.data == "publish")
async def publish_message(callback: CallbackQuery):

    # Проверяем администратора
    if callback.from_user.id != ADMIN_ID:
        await callback.answer(
            "Нет доступа.",
            show_alert=True
        )
        return

    # ID сообщения, на котором находится кнопка
    moderation_message_id = callback.message.message_id

    # Ищем соответствующие данные
    data = pending_messages.get(moderation_message_id)

    if not data:
        await callback.answer(
            "Данные сообщения не найдены.",
            show_alert=True
        )
        return

    # =========================
    # ТЕКСТ
    # =========================

    if data["type"] == "text":

        await bot.send_message(CHANNEL_ID,
            data["content"]
        )

    # =========================
    # МЕДИА
    # =========================

    elif data["type"] == "media":

        await bot.forward_message(
            chat_id=CHANNEL_ID,
            from_chat_id=data["original_chat_id"],
            message_id=data["original_message_id"]
        )

    # Удаляем из ожидающих
    del pending_messages[moderation_message_id]

    # Убираем кнопки
    await callback.message.edit_reply_markup(
        reply_markup=None
    )

    await callback.answer("Опубликовано ✅")


# =========================
# ОТКЛОНИТЬ
# =========================

@dp.callback_query(F.data == "reject")
async def reject_message(callback: CallbackQuery):

    if callback.from_user.id != ADMIN_ID:
        await callback.answer(
            "Нет доступа.",
            show_alert=True
        )
        return

    moderation_message_id = callback.message.message_id

    pending_messages.pop(
        moderation_message_id,
        None
    )

    await callback.message.edit_reply_markup(
        reply_markup=None
    )

    await callback.answer("Отклонено ❌")


# =========================
# ЗАПУСК
# =========================

async def main():
    print("Бот запущен...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())