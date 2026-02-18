"""
Тихий скрипт для получения ID чатов без отправки сообщений.
Просто запустите его, добавьте бота в нужные группы, и он тихо соберёт информацию.

Особенности:
- НЕ отправляет никаких сообщений в чаты
- Логирует информацию о чатах в файл chats_info.txt
- Работает в фоне, собирая информацию о всех чатах, где есть бот
"""

import logging
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, Set

from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes

from config import BOT_TOKEN

# Настройка логирования
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# Файл для сохранения информации о чатах
CHATS_INFO_FILE = Path("chats_info.txt")
# Множество уже обработанных чатов (чтобы не дублировать)
known_chats: Set[int] = set()


def load_known_chats():
    """Загружает список уже известных чатов из файла."""
    if CHATS_INFO_FILE.exists():
        try:
            with open(CHATS_INFO_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip() and "ID чата:" in line:
                        # Пытаемся извлечь ID из строки вида "ID чата: -1234567890"
                        parts = line.split("ID чата:")
                        if len(parts) > 1:
                            try:
                                chat_id = int(parts[1].strip().split()[0])
                                known_chats.add(chat_id)
                            except (ValueError, IndexError):
                                pass
        except Exception as e:
            logger.warning(f"Не удалось загрузить известные чаты: {e}")


def save_chat_info(chat_id: int, chat_type: str, title: str, username: str = None):
    """Сохраняет информацию о чате в файл."""
    if chat_id in known_chats:
        return  # Уже знаем этот чат

    known_chats.add(chat_id)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    info_lines = [
        "=" * 60,
        f"Время обнаружения: {timestamp}",
        f"ID чата: {chat_id}",
        f"Тип чата: {chat_type}",
        f"Название: {title or 'N/A'}",
    ]

    if username:
        info_lines.append(f"Username: @{username}")

    info_lines.append("=" * 60)
    info_lines.append("")

    try:
        with open(CHATS_INFO_FILE, "a", encoding="utf-8") as f:
            f.write("\n".join(info_lines))
        logger.info(
            f"✓ Сохранён чат: {title or 'N/A'} (ID: {chat_id}, тип: {chat_type})"
        )
    except Exception as e:
        logger.error(f"Ошибка при сохранении информации о чате: {e}")


async def silent_chat_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Тихий обработчик сообщений.
    Только собирает информацию о чатах, НЕ отправляет ответы.
    """
    if not update.message:
        return

    chat = update.message.chat
    chat_id = chat.id
    chat_type = chat.type
    title = chat.title or chat.first_name or "N/A"
    username = chat.username

    # Сохраняем информацию о чате
    save_chat_info(chat_id, chat_type, title, username)

    # Логируем в консоль для отладки
    logger.debug(
        f"Обнаружен чат: {title} (ID: {chat_id}, тип: {chat_type}, username: @{username if username else 'N/A'})"
    )


def main():
    """Запуск тихого скрипта для обнаружения чатов."""
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN не установлен в config.py")
        return

    # Загружаем уже известные чаты
    load_known_chats()
    logger.info(f"Загружено {len(known_chats)} известных чатов")

    application = Application.builder().token(BOT_TOKEN).build()

    # Обработчик всех сообщений (тихий, без ответов)
    application.add_handler(MessageHandler(filters.ALL, silent_chat_handler))

    logger.info("=" * 60)
    logger.info("ТИХИЙ РЕЖИМ ОБНАРУЖЕНИЯ ЧАТОВ ЗАПУЩЕН")
    logger.info("=" * 60)
    logger.info("Бот НЕ будет отправлять сообщения в чаты.")
    logger.info("Вся информация сохраняется в файл: chats_info.txt")
    logger.info("")
    logger.info("Инструкция:")
    logger.info("1. Добавьте бота в нужные группы/беседы")
    logger.info("2. В этих чатах отправьте любое сообщение (или просто подождите)")
    logger.info("3. Бот тихо соберёт информацию о чатах")
    logger.info("4. Нажмите Ctrl+C для остановки")
    logger.info("=" * 60)

    try:
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except KeyboardInterrupt:
        logger.info("\nОстановка скрипта...")
        logger.info(f"Всего обнаружено чатов: {len(known_chats)}")
        logger.info(f"Информация сохранена в: {CHATS_INFO_FILE.absolute()}")


if __name__ == "__main__":
    main()

