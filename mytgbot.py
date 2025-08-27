import logging
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, ConversationHandler, filters
import sqlite3
import json

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Состояния для ConversationHandler
WAITING_FOR_CONFIRMATION, WAITING_FOR_CODE, WAITING_FOR_NAME, WAITING_FOR_AUTHOR = range(4)

# ID твоего телеграм аккаунта (замени на свой)
MODERATOR_ID = 5041798650  # Твой ID

# Количество уровней для уведомления модератора
LEVELS_THRESHOLD = 3

# Инициализация базы данных
def init_db():
    conn = sqlite3.connect('levels.db')
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS levels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL,
            name TEXT NOT NULL,
            author TEXT,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()

# Сохранение уровня в базу данных
def save_level(code, name, author):
    conn = sqlite3.connect('levels.db')
    cursor = conn.cursor()
    cursor.execute(
        'INSERT INTO levels (code, name, author) VALUES (?, ?, ?)',
        (code, name, author if author != "_" else None)
    )
    conn.commit()
    level_id = cursor.lastrowid
    conn.close()
    return level_id

# Получение количества уровней ожидающих модерации
def get_pending_levels_count():
    conn = sqlite3.connect('levels.db')
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM levels WHERE status = "pending"')
    count = cursor.fetchone()[0]
    conn.close()
    return count

# Получение уровня для модерации
def get_level_for_moderation():
    conn = sqlite3.connect('levels.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM levels WHERE status = "pending" ORDER BY created_at LIMIT 1')
    level = cursor.fetchone()
    conn.close()
    return level

# Обновление статуса уровня
def update_level_status(level_id, status):
    conn = sqlite3.connect('levels.db')
    cursor = conn.cursor()
    cursor.execute('UPDATE levels SET status = ? WHERE id = ?', (status, level_id))
    conn.commit()
    conn.close()

# Команда /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [['Да', 'Нет']]
    reply_markup = ReplyKeyboardMarkup(keyboard, one_time_keyboard=True)
    
    await update.message.reply_text(
        'Здравствуйте! Вы хотите отправить уровень на модерацию?',
        reply_markup=reply_markup
    )
    return WAITING_FOR_CONFIRMATION

# Обработка ответа на предложение отправить уровень
async def handle_confirmation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_response = update.message.text.lower()
    
    if user_response == 'да':
        await update.message.reply_text(
            'Отправьте код уровня',
            reply_markup=ReplyKeyboardRemove()
        )
        return WAITING_FOR_CODE
    else:
        await update.message.reply_text(
            'Хорошо! Если передумаете - напишите /start',
            reply_markup=ReplyKeyboardRemove()
        )
        return ConversationHandler.END

# Обработка кода уровня
async def handle_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['level_code'] = update.message.text
    
    await update.message.reply_text('Отправьте название уровня')
    return WAITING_FOR_NAME

# Обработка названия уровня
async def handle_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['level_name'] = update.message.text
    
    await update.message.reply_text(
        'Напишите свой ник. Если вы хотите остаться анонимным, отправьте "_".'
    )
    return WAITING_FOR_AUTHOR

# Обработка ника автора и сохранение уровня
async def handle_author(update: Update, context: ContextTypes.DEFAULT_TYPE):
    author = update.message.text
    level_code = context.user_data.get('level_code')
    level_name = context.user_data.get('level_name')
    
    # Сохраняем уровень в базу данных
    level_id = save_level(level_code, level_name, author)
    
    # Очищаем временные данные
    context.user_data.clear()
    
    await update.message.reply_text(
        'Уровень отправлен на модерацию. Он будет одобрен и добавлен в игру в течение трех дней.'
    )
    
    # Проверяем, нужно ли уведомлять модератора
    pending_count = get_pending_levels_count()
    if pending_count >= LEVELS_THRESHOLD:
        await context.bot.send_message(
            chat_id=MODERATOR_ID,
            text=f"Алексей, МАРШ РАБОТАТЬ! Уровней уже {pending_count}!"
        )
        # Отправляем первый уровень на модерацию
        send_level_to_moderator(context)
    
    return ConversationHandler.END

# Отправка уровня модератору
async def send_level_to_moderator(context: ContextTypes.DEFAULT_TYPE):
    level = get_level_for_moderation()
    if level:
        level_id, code, name, author, status, created_at = level
        
        message_text = f"Уровень для модерации:\n\nID: {level_id}\nНазвание: {name}\nАвтор: {author if author else 'Аноним'}\n\nКод уровня:\n{code}"
        
        keyboard = [['✅ Одобрен', '❌ Удалить', '⏰ Потом']]
        reply_markup = ReplyKeyboardMarkup(keyboard, one_time_keyboard=True)
        
        await context.bot.send_message(
            chat_id=MODERATOR_ID,
            text=message_text,
            reply_markup=reply_markup
        )
        context.user_data['current_level_id'] = level_id

# Обработка ответов модератора
async def handle_moderator_response(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.id != MODERATOR_ID:
        return
    
    response = update.message.text
    level_id = context.user_data.get('current_level_id')
    
    if level_id:
        if response == '✅ Одобрен':
            update_level_status(level_id, 'approved')
            await update.message.reply_text("✅ Уровень одобрен и добавлен в базу.")
        elif response == '❌ Удалить':
            update_level_status(level_id, 'rejected')
            await update.message.reply_text("❌ Уровень удален.")
        elif response == '⏰ Потом':
            await update.message.reply_text("⏰ Отложено. Напомню позже.")
        else:
            await update.message.reply_text("Не понял команду. Используйте кнопки.")
        
        # Отправляем следующий уровень, если есть
        send_level_to_moderator(context)

# Отмена диалога
async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        'Диалог прерван. Если хотите отправить уровень, напишите /start',
        reply_markup=ReplyKeyboardRemove()
    )
    return ConversationHandler.END

# Основная функция
def main():
    # Инициализация базы данных
    init_db()
    
    # Токен вашего бота (замените на свой)
    APPLICATION = Application.builder().token("8243828859:AAHYSy-xtoEWciCTJu8qYtRGaUWh4CKiJFo").build()
    
    # Настройка ConversationHandler для пользователей
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            WAITING_FOR_CONFIRMATION: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_confirmation)
            ],
            WAITING_FOR_CODE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_code)
            ],
            WAITING_FOR_NAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_name)
            ],
            WAITING_FOR_AUTHOR: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_author)
            ],
        },
        fallbacks=[CommandHandler('cancel', cancel)]
    )
    
    # Добавляем обработчики
    APPLICATION.add_handler(conv_handler)
    APPLICATION.add_handler(MessageHandler(filters.TEXT & filters.Chat(MODERATOR_ID), handle_moderator_response))
    
    # Запуск бота
    APPLICATION.run_polling()

if __name__ == '__main__':
    main()