import telebot
import yt_dlp
import os
import uuid
import time
from threading import Lock, Thread

from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

TOKEN = "7918160756:AAHSE8CLltq9rbMoDg9_Kf_fvX-J24Yrt6g"
bot = telebot.TeleBot(TOKEN)

DOWNLOAD_FOLDER = "downloads"
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

user_last_action = {}
pending_urls = {}
lock = Lock()

# ======================
# أدوات
# ======================

def is_spam(chat_id):
    now = time.time()
    last = user_last_action.get(chat_id, 0)

    if now - last < 3:
        return True

    user_last_action[chat_id] = now
    return False


def is_youtube(url):
    return "youtube.com" in url or "youtu.be" in url

# ======================
# التحميل
# ======================

def download_media(chat_id, url, mode):
    uid = str(uuid.uuid4())
    output = os.path.join(DOWNLOAD_FOLDER, f"{uid}.%(ext)s")

    msg = bot.send_message(chat_id, "⏳ جاري التحميل...")

    last_update = -1
    file_path = None

    def hook(d):
        nonlocal last_update

        if d.get("status") != "downloading":
            return

        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        downloaded = d.get("downloaded_bytes", 0)

        if not total:
            return

        percent = int(downloaded * 100 / total)

        if percent // 5 != last_update:
            last_update = percent // 5
            try:
                bot.edit_message_text(
                    f"📥 جاري التحميل... {percent}%",
                    chat_id,
                    msg.message_id
                )
            except:
                pass

    ydl_opts = {
        "outtmpl": output,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 30,
        "progress_hooks": [hook],
        "http_headers": {"User-Agent": "Mozilla/5.0"},
    }

    if mode == "audio":
        ydl_opts.update({
            "format": "bestaudio/best",
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }]
        })
    else:
        ydl_opts.update({
            "format": "bv*+ba/best",
            "merge_output_format": "mp4"
        })

    for i in range(3):
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)

                temp = ydl.prepare_filename(info)
                base = os.path.splitext(temp)[0]

                for ext in [".mp4", ".mp3", ".m4a", ".webm", ".mkv"]:
                    if os.path.exists(base + ext):
                        file_path = base + ext
                        break

            break

        except Exception as e:
            if i == 2:
                bot.send_message(chat_id, f"❌ فشل التحميل:\n{e}")
                return
            time.sleep(2)

    if not file_path or not os.path.exists(file_path):
        bot.send_message(chat_id, "❌ لم يتم العثور على الملف")
        return

    try:
        with open(file_path, "rb") as f:
            if mode == "audio":
                bot.send_audio(chat_id, f)
            else:
                bot.send_video(chat_id, f)

        bot.send_message(chat_id, "✅ تم الإرسال")

    finally:
        try:
            os.remove(file_path)
        except:
            pass

# ======================
# استقبال الرسائل
# ======================

@bot.message_handler(func=lambda message: True)
def handle(message):
    chat_id = message.chat.id
    url = (message.text or "").strip()

    if is_spam(chat_id):
        bot.reply_to(message, "⏳ انتظر 3 ثواني")
        return

    if not url.startswith(("http://", "https://")):
        bot.reply_to(message, "❌ رابط غير صحيح")
        return

    uid = str(uuid.uuid4())

    with lock:
        pending_urls[uid] = url

    if is_youtube(url):
        markup = InlineKeyboardMarkup()
        markup.add(
            InlineKeyboardButton("🎬 فيديو", callback_data=f"video|{uid}"),
            InlineKeyboardButton("🎧 صوت", callback_data=f"audio|{uid}")
        )
        bot.send_message(chat_id, "اختر النوع:", reply_markup=markup)
    else:
        Thread(
            target=download_media,
            args=(chat_id, url, "video"),
            daemon=True
        ).start()

# ======================
# الأزرار
# ======================

@bot.callback_query_handler(func=lambda call: True)
def callback(call):
    bot.answer_callback_query(call.id)

    try:
        mode, uid = call.data.split("|")

        with lock:
            url = pending_urls.pop(uid, None)

        if not url:
            bot.send_message(call.message.chat.id, "❌ الرابط غير صالح")
            return

        Thread(
            target=download_media,
            args=(call.message.chat.id, url, mode),
            daemon=True
        ).start()

    except:
        bot.send_message(call.message.chat.id, "❌ حدث خطأ")

# ======================
# تشغيل
# ======================

bot.infinity_polling(skip_pending=True)