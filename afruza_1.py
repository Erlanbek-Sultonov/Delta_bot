

#!=============================================================================================
import os
import logging
import sqlite3
import io
import time
from typing import Tuple

import requests
from PIL import Image
import pytesseract
from rapidfuzz import process as rf_process, fuzz as rf_fuzz
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
    CallbackQueryHandler,
)

# ==================== TOKEN - .env FAYLSIZ ====================
TELEGRAM_TOKEN = "8556807201:AAFC8maGJftF4UsK04dn3l2uTOC2gc8WBtc"  # O'zingizning to'liq tokenizni qo'ying
ADMIN_ID = 123456789  # O'zingizning Telegram ID ingizni qo'ying

# AI kalitlari - yangilangan
OPENAI_API_KEY = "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"  # OpenAI kalitingizni qo'ying
DEEPSEEK_API_KEY = "sk-30f78e8aca8443fa8e65d5a80cacb334"  # DeepSeek kalitingizni qo'ying

print(f"✅ Token qabul qilindi: {TELEGRAM_TOKEN}")
print(f"✅ Admin ID: {ADMIN_ID}")

# ==================== QOLGAN SOZLAMALAR ====================
DB_PATH = "meds.db"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_MODEL = "gpt-3.5-turbo"
DEEPSEEK_URL = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_MODEL = "deepseek-chat"

LANGUAGES = {"uz": "O'zbek", "ru": "Русский", "en": "English"}
USER_LANG = {}

def main_menu():
    return ReplyKeyboardMarkup(
        [
            ["🔍 Dori qidirish", "📸 Rasm orqali aniqlash"],
            ["🌐 Tilni tanlash", "📂 Kategoriyalar"],
            ["🤖 AI bilan so'rash", "🛠 Admin panel"],
        ],
        resize_keyboard=True,
    )

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ==================== DATABASE FUNCTIONS ====================
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    c.execute("""
        CREATE TABLE IF NOT EXISTS medicines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE,
            category TEXT,
            description TEXT,
            indications TEXT,
            contraindications TEXT
        )
    """)
    
    test_medicines = [
        ("Paracetamol", "Og'riq qoldiruvchi", "Og'riq va isitmani kamaytiradi", "Bosh og'rig'i, tish og'rig'i", "Jigar kasalligi"),
        ("Aspirin", "Og'riq qoldiruvchi", "Yallig'lanishga qarshi", "Bosh og'rig'i, artrit", "Qon ketishi, oshqozon yarasi"),
        ("Ibuprofen", "Og'riq qoldiruvchi", "Og'riq va yallig'lanishni kamaytiradi", "Bosh og'rig'i, mushak og'rig'i", "Oshqozon yarasi"),
        ("Amoxicillin", "Antibiotik", "Bakterial infektsiyalarga qarshi", "Nafas olish yo'llari infektsiyasi", "Penitsillinga allergiya"),
        ("Vitamin C", "Vitamin", "Immunitetni mustahkamlaydi", "Vitamin yetishmovchiligi", "Hech qanday"),
        ("Analgin", "Og'riq qoldiruvchi", "Kuchli og'riqlarni kamaytiradi", "Bosh og'rig'i, tana og'rig'i", "Qon kasalliklari"),
        ("Noshpa", "Spazmolitik", "Mushak spazmlarini yechadi", "Oshqozon og'rig'i", "Yurak muammolari")
    ]
    
    for med in test_medicines:
        try:
            c.execute("""
                INSERT OR IGNORE INTO medicines (name, category, description, indications, contraindications) 
                VALUES (?, ?, ?, ?, ?)
            """, med)
        except Exception as e:
            print(f"Xato meditsina qo'shishda: {e}")
    
    conn.commit()
    conn.close()
    print("✅ Database initialized with 7 test medicines")

def db_add_medicine(name, category, description, indications, contraindications):
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("""
            INSERT INTO medicines (name, category, description, indications, contraindications) 
            VALUES (?, ?, ?, ?, ?)
        """, (name, category, description, indications, contraindications))
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        return False

def db_search_medicines(query, limit=10):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, name FROM medicines")
    rows = c.fetchall()
    conn.close()
    
    if not rows:
        return []
    
    names = [r[1] for r in rows]
    results = rf_process.extract(query, names, scorer=rf_fuzz.WRatio, limit=limit)
    
    top_results = []
    for name, score, idx in results:
        med_id = rows[idx][0]
        top_results.append((med_id, name, score))
    
    return top_results

def db_get_medicine_by_id(med_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT * FROM medicines WHERE id = ?", (med_id,))
    row = c.fetchone()
    conn.close()
    return row

def db_list_medicines(limit=100):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, name, category FROM medicines ORDER BY name LIMIT ?", (limit,))
    rows = c.fetchall()
    conn.close()
    return rows

def db_get_categories():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT DISTINCT category FROM medicines WHERE category IS NOT NULL AND category != ''")
    rows = c.fetchall()
    conn.close()
    return [row[0] for row in rows]

# ==================== YANGILANGAN AI FUNCTIONS ====================
def test_ai_keys():
    """AI kalitlarini test qilish"""
    print("\n=== AI KALITLARINI TEKSHIRISH ===")
    
    if OPENAI_API_KEY and OPENAI_API_KEY.startswith("sk-"):
        print("✅ OpenAI API Key: Mavjud")
        # Test OpenAI
        try:
            headers = {"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"}
            data = {"model": "gpt-3.5-turbo", "messages": [{"role": "user", "content": "test"}], "max_tokens": 5}
            response = requests.post(OPENAI_URL, headers=headers, json=data, timeout=10)
            if response.status_code == 200:
                print("✅ OpenAI: Ishlamoqda")
            else:
                print(f"❌ OpenAI: Xato {response.status_code}")
        except Exception as e:
            print(f"❌ OpenAI: {e}")
    else:
        print("❌ OpenAI API Key: Mavjud emas yoki noto'g'ri format")
    
    if DEEPSEEK_API_KEY and DEEPSEEK_API_KEY.startswith("sk-"):
        print("✅ DeepSeek API Key: Mavjud")
        # Test DeepSeek
        try:
            headers = {"Authorization": f"Bearer {DEEPSEEK_API_KEY}", "Content-Type": "application/json"}
            data = {"model": "deepseek-chat", "messages": [{"role": "user", "content": "test"}], "max_tokens": 5}
            response = requests.post(DEEPSEEK_URL, headers=headers, json=data, timeout=10)
            if response.status_code == 200:
                print("✅ DeepSeek: Ishlamoqda")
            else:
                print(f"❌ DeepSeek: Xato {response.status_code}")
        except Exception as e:
            print(f"❌ DeepSeek: {e}")
    else:
        print("❌ DeepSeek API Key: Mavjud emas yoki noto'g'ri format")

def ask_ai(user_id, user_text, length="short"):
    lang = USER_LANG.get(user_id, "uz")
    
    system_prompt = {
        "uz": "Siz tibbiy yordamchi AI. Javoblarni qisqa, aniq va ehtiyotkorona bering. Shifokor o'rnini bosa olmaysiz.",
        "ru": "Вы — медицинский помощник. Отвечайте кратко, ясно и осторожно. Не заменяйте врача.",
        "en": "You are a medical assistant. Answer concisely and carefully. Do not replace professional medical advice."
    }.get(lang, "uz")
    
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_text}
    ]
    
    max_tokens = 300 if length == "short" else 600
    
    print(f"AI so'rovi: {user_text[:50]}...")
    
    # Try OpenAI first
    if OPENAI_API_KEY and OPENAI_API_KEY.startswith("sk-"):
        try:
            headers = {
                "Authorization": f"Bearer {OPENAI_API_KEY}",
                "Content-Type": "application/json"
            }
            data = {
                "model": OPENAI_MODEL,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": 0.3
            }
            print("OpenAI ga so'rov yuborilmoqda...")
            response = requests.post(OPENAI_URL, headers=headers, json=data, timeout=30)
            print(f"OpenAI javob kodi: {response.status_code}")
            
            if response.status_code == 200:
                result = response.json()
                answer = result["choices"][0]["message"]["content"]
                print("✅ OpenAI dan javob olindi")
                return answer, "OpenAI"
            else:
                print(f"OpenAI xatosi: {response.status_code} - {response.text}")
        except Exception as e:
            print(f"OpenAI xatosi: {e}")
    
    # Try DeepSeek as fallback
    if DEEPSEEK_API_KEY and DEEPSEEK_API_KEY.startswith("sk-"):
        try:
            headers = {
                "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
                "Content-Type": "application/json"
            }
            data = {
                "model": DEEPSEEK_MODEL,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": 0.3
            }
            print("DeepSeek ga so'rov yuborilmoqda...")
            response = requests.post(DEEPSEEK_URL, headers=headers, json=data, timeout=30)
            print(f"DeepSeek javob kodi: {response.status_code}")
            
            if response.status_code == 200:
                result = response.json()
                answer = result["choices"][0]["message"]["content"]
                print("✅ DeepSeek dan javob olindi")
                return answer, "DeepSeek"
            else:
                print(f"DeepSeek xatosi: {response.status_code} - {response.text}")
        except Exception as e:
            print(f"DeepSeek xatosi: {e}")
    
    # Agar AI kalitlar bo'lmasa yoki ishlamasa, smart javob berish
    print("AI kalitlari ishlamayapti, smart javob berilmoqda...")
    
    smart_responses = {
        "uz": {
            "salom": "Assalomu alaykum! Men Shifo botman. Sizga qanday yordam bera olaman?",
            "rahmat": "Arzimaydi! Yana savolingiz bo'lsa, murojaat qiling.",
            "dori": "Dori haqida ma'lumot olish uchun '🔍 Dori qidirish' tugmasini bosing yoki dori nomini yozing.",
            "tibbiy": "Tibbiy masalalar bo'yicha har doim shifokor bilan maslahatlashingizni tavsiya qilamiz.",
            "default": "Kechirasiz, AI xizmati hozircha mavjud emas. Dori qidirish uchun '🔍 Dori qidirish' tugmasini bosing yoki dori nomini yozing."
        },
        "ru": {
            "привет": "Здравствуйте! Я бот Shifo. Чем могу вам помочь?",
            "спасибо": "Пожалуйста! Если у вас есть еще вопросы, обращайтесь.",
            "лекарство": "Для получения информации о лекарствах нажмите '🔍 Dori qidirish' или введите название лекарства.",
            "медицинский": "По медицинским вопросам всегда советуем проконсультироваться с врачом.",
            "default": "Извините, сервис AI временно недоступен. Для поиска лекарств нажмите '🔍 Dori qidirish' или введите название лекарства."
        },
        "en": {
            "hello": "Hello! I'm Shifo bot. How can I help you?",
            "thanks": "You're welcome! If you have more questions, feel free to ask.",
            "medicine": "For medicine information, press '🔍 Dori qidirish' or type the medicine name.",
            "medical": "For medical issues, we always recommend consulting a doctor.",
            "default": "Sorry, AI service is temporarily unavailable. For medicine search, press '🔍 Dori qidirish' or type the medicine name."
        }
    }
    
    lang_responses = smart_responses.get(lang, smart_responses["uz"])
    user_text_lower = user_text.lower()
    
    # Smart javob qaytarish
    for key, response in lang_responses.items():
        if key in user_text_lower and key != "default":
            return response, "Smart Bot"
    
    return lang_responses["default"], "Smart Bot"

# ==================== HANDLERS ====================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 Assalomu alaykum! Shifo botga xush kelibsiz!\n\n"
        "Bu bot orqali:\n"
        "• 🔍 Dori qidirish\n" 
        "• 📸 Rasm orqali dori aniqlash\n"
        "• 🤖 AI bilan suhbatlashish\n"
        "• 📂 Kategoriyalar bo'yicha qidirish\n\n"
        "⚠️ Eslatma: Bot shifokor o'rnini bosa olmaydi!",
        reply_markup=main_menu()
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Yordam: Menyudan kerakli bo'limni tanlang yoki dori nomini yozing.")

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    user_id = update.effective_user.id
    
    # Menu handlers
    if text == "🔍 Dori qidirish":
        await update.message.reply_text("Dori nomini yozing:")
        return
        
    elif text == "📸 Rasm orqali aniqlash":
        await update.message.reply_text("Dori rasmini yuboring:")
        return
        
    elif text == "🌐 Tilni tanlash":
        keyboard = []
        for code, name in LANGUAGES.items():
            keyboard.append([InlineKeyboardButton(name, callback_data=f"lang_{code}")])
        await update.message.reply_text(
            "Tilni tanlang:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
        
    elif text == "📂 Kategoriyalar":
        categories = db_get_categories()
        if not categories:
            await update.message.reply_text("Hozircha kategoriyalar mavjud emas.")
            return
            
        keyboard = []
        for cat in categories:
            keyboard.append([InlineKeyboardButton(cat, callback_data=f"cat_{cat}")])
        await update.message.reply_text(
            "Kategoriyani tanlang:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
        
    elif text == "🤖 AI bilan so'rash":
        await update.message.reply_text("Savolingizni yozing:")
        context.user_data['ai_mode'] = True
        return
        
    elif text == "🛠 Admin panel":
        if user_id == ADMIN_ID:
            keyboard = [
                [InlineKeyboardButton("➕ Dori qo'shish", callback_data="admin_add")],
                [InlineKeyboardButton("📋 Dorilar ro'yxati", callback_data="admin_list")],
            ]
            await update.message.reply_text(
                "Admin panel:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        else:
            await update.message.reply_text("❌ Siz admin emassiz!")
        return
    
    # Admin add medicine flow
    if user_id == ADMIN_ID and context.user_data.get('admin_adding'):
        step = context.user_data.get('add_step')
        
        if step == 'name':
            context.user_data['med_name'] = text
            context.user_data['add_step'] = 'category'
            await update.message.reply_text("Kategoriyani kiriting:")
            return
            
        elif step == 'category':
            context.user_data['med_category'] = text
            context.user_data['add_step'] = 'description'
            await update.message.reply_text("Tavsifni kiriting:")
            return
            
        elif step == 'description':
            context.user_data['med_description'] = text
            context.user_data['add_step'] = 'indications'
            await update.message.reply_text("Ko'rsatmalarni kiriting:")
            return
            
        elif step == 'indications':
            context.user_data['med_indications'] = text
            context.user_data['add_step'] = 'contraindications'
            await update.message.reply_text("Qarshi ko'rsatmalarni kiriting:")
            return
            
        elif step == 'contraindications':
            context.user_data['med_contraindications'] = text
            
            # Save to database
            success = db_add_medicine(
                context.user_data['med_name'],
                context.user_data['med_category'],
                context.user_data['med_description'],
                context.user_data['med_indications'],
                context.user_data['med_contraindications']
            )
            
            # Clear admin state
            for key in ['admin_adding', 'add_step', 'med_name', 'med_category', 'med_description', 'med_indications', 'med_contraindications']:
                context.user_data.pop(key, None)
            
            if success:
                await update.message.reply_text("✅ Dori muvaffaqiyatli qo'shildi!")
            else:
                await update.message.reply_text("❌ Bu nom bilan dori allaqachon mavjud!")
            return
    
    # AI mode
    if context.user_data.get('ai_mode'):
        context.user_data['ai_mode'] = False
        await update.message.reply_text("🔄 Javob tayyorlanmoqda...")
        
        try:
            answer, provider = ask_ai(user_id, text)
            disclaimer = {
                "uz": "\n\n⚠️ Eslatma: Bu umumiy ma'lumot. Davolanish uchun shifokor bilan maslahatlashing.",
                "ru": "\n\n⚠️ Примечание: Это общая информация. Для лечения обратитесь к врачу.",
                "en": "\n\n⚠️ Note: This is general information. Consult a doctor for treatment."
            }.get(USER_LANG.get(user_id, "uz"))
            
            await update.message.reply_text(f"🤖 {provider}:\n\n{answer}{disclaimer}")
        except Exception as e:
            print(f"AI xatosi: {e}")
            await update.message.reply_text("❌ AI javob berishda xatolik yuz berdi.")
        return
    
    # Medicine search
    if text and len(text) > 1:
        results = db_search_medicines(text)
        if results:
            keyboard = []
            for med_id, name, score in results:
                keyboard.append([InlineKeyboardButton(f"{name} ({score:.0f}%)", callback_data=f"med_{med_id}")])
            
            await update.message.reply_text(
                f"🔍 '{text}' bo'yicha topilgan dorilar:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        else:
            await update.message.reply_text(
                "❌ Hech narsa topilmadi. Boshqa so'z yoki dori nomini yozing."
            )
    else:
        await update.message.reply_text(
            "Iltimos, dori nomini yozing yoki menyudan tanlang."
        )

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🔄 Rasm tahlil qilinmoqda...")
    
    try:
        photo_file = await update.message.photo[-1].get_file()
        bio = io.BytesIO()
        await photo_file.download_to_memory(bio)
        
        image = Image.open(bio)
        extracted_text = pytesseract.image_to_string(image, lang='eng+rus')
        
        if extracted_text.strip():
            # Use first line for search
            first_line = extracted_text.split('\n')[0].strip()
            await update.message.reply_text(f"📄 Rasmdan topilgan matn: {first_line}")
            
            results = db_search_medicines(first_line)
            if results:
                keyboard = []
                for med_id, name, score in results:
                    keyboard.append([InlineKeyboardButton(f"{name} ({score:.0f}%)", callback_data=f"med_{med_id}")])
                
                await update.message.reply_text(
                    "Topilgan dorilar:",
                    reply_markup=InlineKeyboardMarkup(keyboard)
                )
            else:
                await update.message.reply_text("❌ Bu matn bo'yicha dori topilmadi.")
        else:
            await update.message.reply_text("❌ Rasmda matn topilmadi.")
            
    except Exception as e:
        logger.error(f"OCR error: {e}")
        await update.message.reply_text("❌ Rasmni qayta ishlashda xatolik yuz berdi.")

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    
    user_id = query.from_user.id
    
    # Language selection
    if data.startswith("lang_"):
        lang_code = data.split("_")[1]
        USER_LANG[user_id] = lang_code
        lang_name = LANGUAGES.get(lang_code, lang_code)
        await query.edit_message_text(f"✅ Til o'zgartirildi: {lang_name}")
    
    # Category selection
    elif data.startswith("cat_"):
        category = data.split("_")[1]
        medicines = db_list_medicines()
        category_meds = [med for med in medicines if med[2] == category]
        
        if category_meds:
            text = f"📂 {category} kategoriyasidagi dorilar:\n\n"
            for med in category_meds:
                text += f"• {med[1]}\n"
            await query.edit_message_text(text)
        else:
            await query.edit_message_text(f"❌ '{category}' kategoriyasida dorilar topilmadi.")
    
    # Medicine details
    elif data.startswith("med_"):
        med_id = int(data.split("_")[1])
        medicine = db_get_medicine_by_id(med_id)
        
        if medicine:
            text = f"💊 {medicine[1]}\n\n"
            text += f"📁 Kategoriya: {medicine[2] or 'Noma\'lum'}\n\n"
            text += f"📝 Tavsif: {medicine[3] or 'Mavjud emas'}\n\n"
            text += f"✅ Ko'rsatmalar: {medicine[4] or 'Mavjud emas'}\n\n"
            text += f"❌ Qarshi ko'rsatmalar: {medicine[5] or 'Mavjud emas'}"
            
            await query.edit_message_text(text)
        else:
            await query.edit_message_text("❌ Dori topilmadi.")
    
    # Admin functions
    elif data == "admin_add" and user_id == ADMIN_ID:
        context.user_data['admin_adding'] = True
        context.user_data['add_step'] = 'name'
        await query.edit_message_text("➕ Yangi dori qo'shish:\nDori nomini kiriting:")
    
    elif data == "admin_list" and user_id == ADMIN_ID:
        medicines = db_list_medicines()
        if medicines:
            text = "📋 Barcha dorilar:\n\n"
            for med in medicines:
                text += f"{med[0]}. {med[1]} - {med[2]}\n"
            await query.edit_message_text(text)
        else:
            await query.edit_message_text("❌ Hozircha dorilar mavjud emas.")

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Xatolik: {context.error}")
    try:
        await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text="❌ Botda xatolik yuz berdi. Iltimos keyinroq urinib ko'ring."
        )
    except Exception:
        pass

# ==================== MAIN FUNCTION ====================
def main():
    # Database ni ishga tushirish
    init_db()
    
    # AI kalitlarini tekshirish
    test_ai_keys()
    
    # Botni yaratish
    try:
        application = ApplicationBuilder().token(TELEGRAM_TOKEN).build()
        
        # Handlerlarni qo'shish
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CommandHandler("help", help_command))
        application.add_handler(CallbackQueryHandler(button_handler))
        application.add_handler(MessageHandler(filters.PHOTO, handle_photo))
        application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
        application.add_error_handler(error_handler)
        
        print("🚀 Bot ishga tushdi...")
        print("📱 Endi Telegramda botni oching va /start bosing")
        application.run_polling()
        
    except Exception as e:
        print(f"❌ Botni ishga tushirishda xatolik: {e}")

if __name__ == "__main__":
    main()