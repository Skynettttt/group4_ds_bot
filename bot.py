"""
Telegram бот для фильтрации и пересылки сообщений о списаниях овощей.
Фильтрует сообщения по номерам ДС группы 4 и пересылает их в целевую беседу.

Особенности:
- текстовые сообщения и фото с подписью форвардятся как есть;
- альбомы (несколько фото в одном сообщении) пересылаются как ОДИН альбом
  через send_media_group, если в подписи есть ДС из списка.
"""

import asyncio
import logging
import re
from typing import Any, Dict, List

from telegram import Update, InputMediaPhoto
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import BOT_TOKEN, SOURCE_CHAT_ID, TARGET_CHAT_ID, GROUP_4_DS_LIST

# --------------------------------------------------
# Логирование
# --------------------------------------------------

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# Буфер медиа‑групп: media_group_id -> список сообщений (частей альбома)
media_group_buffer: Dict[int, List] = {}
# Доп. информация по альбому: подпись, найденные ДС, исходный чат
media_group_info: Dict[int, Dict[str, Any]] = {}
# Запланированные задачи на отправку альбомов
media_group_tasks: Dict[int, asyncio.Task] = {}

# Сколько секунд ждать «тишины» после последнего фото альбома,
# прежде чем отправлять его целиком
ALBUM_IDLE_TIMEOUT = 3.0

# --------------------------------------------------
# Вспомогательные функции
# --------------------------------------------------


def extract_ds_numbers(text: str) -> List[int]:
    """
    Извлекает все номера ДС из текста.

    Ищет 4‑значные числа:
    - "5504 сегодняшняя поставка"
    - "Магазин 6602 нектарины"
    - "Дс 6036 апельсины" и т.п.
    """
    if not text:
        return []

    ds_numbers: List[int] = []

    # Паттерн 1: "Дс"/"ДС"/"магазин" + 4 цифры
    pattern_ds = r"(?:^|\s)(?:Д[Сс]|магазин|Магазин)\s*(\d{4})(?:\s|$|[^\d])"
    for m in re.findall(pattern_ds, text, re.IGNORECASE):
        try:
            num = int(m)
            if num not in ds_numbers:
                ds_numbers.append(num)
        except ValueError:
            pass

    # Паттерн 2: просто 4‑значное число
    pattern_standalone = r"(?:^|\s)(\d{4})(?:\s|$|[^\d])"
    for m in re.findall(pattern_standalone, text):
        try:
            num = int(m)
            if num not in ds_numbers:
                ds_numbers.append(num)
        except ValueError:
            pass

    return ds_numbers


def is_group_4_ds(ds_number: int) -> bool:
    """Проверяет, принадлежит ли номер ДС группе 4."""
    return ds_number in GROUP_4_DS_LIST


# --------------------------------------------------
# Хендлеры
# --------------------------------------------------


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Обрабатывает входящие сообщения.

    - Обычные сообщения (текст/фото с подписью) форвардятся как есть.
    - Альбомы (media_group_id) пересылаются одной медиа‑группой,
      если в подписи есть ДС из списка группы 4.
    """
    message = update.message
    if not message:
        return

    # Фильтр по исходному чату
    if SOURCE_CHAT_ID and message.chat_id != SOURCE_CHAT_ID:
        return

    media_group_id = message.media_group_id

    # Лог для отладки альбомов
    logger.info(
        f"[MSG] id={message.message_id}, media_group_id={media_group_id}, "
        f"has_photo={bool(message.photo)}, "
        f"text={repr(message.text) if message.text else None}, "
        f"caption={repr(message.caption) if message.caption else None}"
    )

    # Текст для поиска ДС (для одиночных сообщений и подписей к альбомам)
    text = message.text or message.caption or ""
    ds_numbers = extract_ds_numbers(text)

    # -----------------------------------------
    # Обработка альбомов (media_group_id + фото)
    # -----------------------------------------
    if media_group_id and message.photo:
        # Всегда буферизуем все части альбома
        group = media_group_buffer.setdefault(media_group_id, [])
        group.append(message)

        # Проверяем, есть ли ДС группы 4 в этом сообщении
        group_4_ds_found = [n for n in ds_numbers if is_group_4_ds(n)]

        # Если в какой‑то части альбома нашли нужные ДС — запоминаем инфу об альбоме
        if group_4_ds_found:
            info = media_group_info.get(media_group_id)
            if not info:
                media_group_info[media_group_id] = {
                    "caption": text,
                    "group_4_ds": group_4_ds_found,
                    "source_chat_id": message.chat_id,
                }
            else:
                # Обновляем список ДС (объединяем уникальные значения)
                existing = info.get("group_4_ds", [])
                merged = list({*existing, *group_4_ds_found})
                info["group_4_ds"] = merged

        # Если у альбома уже есть инфа (значит, ДС мы нашли в одной из частей),
        # нужно (пере)запланировать отправку всего альбома.
        if media_group_id in media_group_info:
            if not TARGET_CHAT_ID:
                logger.warning(
                    f"[WARN] Нашли ДС {media_group_info[media_group_id]['group_4_ds']}, "
                    f"но TARGET_CHAT_ID не установлен."
                )
                return

            # Отменяем предыдущую задачу на отправку (если была)
            old_task = media_group_tasks.get(media_group_id)
            if old_task and not old_task.done():
                old_task.cancel()

            # Планируем отправку через ALBUM_IDLE_TIMEOUT секунд «тишины»
            media_group_tasks[media_group_id] = asyncio.create_task(
                send_media_group_later(media_group_id)
            )

        # Части альбома никогда не пересылаем поодиночке
        return

    # -----------------------------------------
    # Обычные сообщения (не альбомы)
    # -----------------------------------------
    if not (message.text or message.caption):
        return

    if not ds_numbers:
        return

    group_4_ds_found = [n for n in ds_numbers if is_group_4_ds(n)]
    if not group_4_ds_found:
        return

    if not TARGET_CHAT_ID:
        logger.warning(
            f"[WARN] Нашли ДС {group_4_ds_found}, но TARGET_CHAT_ID не установлен. "
            f"Текст: {text[:100]}"
        )
        return

    try:
        await message.forward(chat_id=TARGET_CHAT_ID)
        logger.info(
            f"[OK] Переслано сообщение с ДС {group_4_ds_found} "
            f"из чата {message.chat_id} в {TARGET_CHAT_ID}"
        )
    except Exception as e:
        logger.error(f"[ERROR] Ошибка при пересылке сообщения: {e}")


async def send_media_group_later(media_group_id: int):
    """Ждет паузу и отправляет собранный альбом целиком."""
    try:
        await asyncio.sleep(ALBUM_IDLE_TIMEOUT)
    except asyncio.CancelledError:
        return

    info = media_group_info.pop(media_group_id, None)
    messages = media_group_buffer.pop(media_group_id, [])
    media_group_tasks.pop(media_group_id, None)

    if not info or not messages:
        return

    group_4_ds_found = info.get("group_4_ds", [])
    caption = info.get("caption") or ""
    source_chat_id = info.get("source_chat_id")

    # Сортируем по message_id, чтобы сохранить порядок в альбоме
    messages.sort(key=lambda m: m.message_id)

    media: List[InputMediaPhoto] = []
    for idx, msg in enumerate(messages):
        if not msg.photo:
            continue
        file_id = msg.photo[-1].file_id  # самое большое фото
        if idx == 0:
            media.append(InputMediaPhoto(media=file_id, caption=caption))
        else:
            media.append(InputMediaPhoto(media=file_id))

    if not media:
        return

    from telegram import Bot  # локальный импорт, чтобы избежать циклов
    bot = Bot(token=BOT_TOKEN)

    try:
        await bot.send_media_group(chat_id=TARGET_CHAT_ID, media=media)
        logger.info(
            f"[OK] Отправлен альбом ({len(media)} фото), ДС {group_4_ds_found} "
            f"из чата {source_chat_id} в {TARGET_CHAT_ID}"
        )
    except Exception as e:
        logger.error(f"[ERROR] Ошибка при отправке альбома: {e}")


async def chat_id_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /chatid — показывает ID текущего чата."""
    message = update.message
    chat = message.chat

    info = (
        f"ID чата: `{chat.id}`\n\n"
        f"Тип чата: {chat.type}\n"
        f"Название: {chat.title or chat.first_name or 'N/A'}\n\n"
        f"Скопируйте этот ID и установите в config.py."
    )

    await message.reply_text(info, parse_mode="Markdown")


# --------------------------------------------------
# main
# --------------------------------------------------


def main():
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN не установлен в config.py")
        return

    application = Application.builder().token(BOT_TOKEN).build()

    # /chatid
    application.add_handler(CommandHandler("chatid", chat_id_command))

    # Все текстовые и медиа‑сообщения
    message_filter = filters.ALL
    application.add_handler(MessageHandler(message_filter, handle_message))

    logger.info("=" * 60)
    logger.info("БОТ ЗАПУЩЕН")
    logger.info(f"SOURCE_CHAT_ID: {SOURCE_CHAT_ID}")
    logger.info(f"TARGET_CHAT_ID: {TARGET_CHAT_ID}")
    logger.info("=" * 60)

    # Запуск с обработкой ошибок и автоматическим переподключением
    try:
        application.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,  # Игнорировать старые обновления при перезапуске
            close_loop=False,  # Не закрывать event loop при ошибках
        )
    except KeyboardInterrupt:
        logger.info("Бот остановлен пользователем")
    except Exception as e:
        logger.error(f"Критическая ошибка: {e}")
        raise


if __name__ == "__main__":
    main()
