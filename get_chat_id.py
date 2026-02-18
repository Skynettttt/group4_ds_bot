"""
Вспомогательный скрипт для получения ID чата
Запустите этот скрипт и отправьте боту сообщение в нужном чате
"""

import logging
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes
from config import BOT_TOKEN

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)


async def show_chat_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показывает ID чата и информацию о сообщении"""
    message = update.message
    chat = message.chat
    
    info = f"""
📋 Информация о чате:

ID чата: {chat.id}
Тип чата: {chat.type}
Название: {chat.title or chat.first_name or 'N/A'}

💬 Информация о сообщении:
ID сообщения: {message.message_id}
Отправитель: {message.from_user.first_name if message.from_user else 'N/A'}
Текст: {message.text or message.caption or '(нет текста)'}
"""
    
    await message.reply_text(info)
    logger.info(f"Chat ID: {chat.id}, Type: {chat.type}, Title: {chat.title}")


def main():
    """Запуск скрипта для получения ID чата"""
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN не установлен в config.py")
        return
    
    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(MessageHandler(filters.ALL, show_chat_id))
    
    logger.info("Скрипт запущен! Отправьте боту любое сообщение в нужном чате.")
    logger.info("Бот покажет ID чата. Нажмите Ctrl+C для остановки.")
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

