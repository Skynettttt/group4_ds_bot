"""
Скрипт для получения ID чата по username (для публичных групп/каналов).
Используйте, если знаете username группы (например, @groupname).

Пример использования:
    python get_chat_by_username.py @mygroup
    python get_chat_by_username.py mygroup  (без @ тоже работает)
"""

import sys
import asyncio
import logging
from telegram import Bot
from config import BOT_TOKEN

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


async def get_chat_info(username: str):
    """Получает информацию о чате по username."""
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN не установлен в config.py")
        return

    # Убираем @ если есть
    username = username.lstrip("@")

    bot = Bot(token=BOT_TOKEN)

    try:
        chat = await bot.get_chat(f"@{username}")
        logger.info("=" * 60)
        logger.info("ИНФОРМАЦИЯ О ЧАТЕ")
        logger.info("=" * 60)
        logger.info(f"ID чата: {chat.id}")
        logger.info(f"Тип чата: {chat.type}")
        logger.info(f"Название: {chat.title or chat.first_name or 'N/A'}")
        logger.info(f"Username: @{chat.username or 'N/A'}")
        logger.info("=" * 60)
        logger.info("")
        logger.info("Скопируйте ID чата и установите в config.py:")
        logger.info(f"SOURCE_CHAT_ID = {chat.id}  # {chat.title or chat.first_name}")
    except Exception as e:
        logger.error(f"Ошибка при получении информации о чате: {e}")
        logger.error("Возможные причины:")
        logger.error("1. Бот не добавлен в группу (для приватных групп)")
        logger.error("2. Неправильный username")
        logger.error("3. Группа не существует")


def main():
    """Главная функция."""
    if len(sys.argv) < 2:
        logger.error("Использование: python get_chat_by_username.py <username>")
        logger.error("Пример: python get_chat_by_username.py @mygroup")
        return

    username = sys.argv[1]
    asyncio.run(get_chat_info(username))


if __name__ == "__main__":
    main()

