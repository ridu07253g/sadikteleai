import asyncio
import json
import os
import re
import threading
import logging
import requests
from flask import Flask
from telegram import Update, BotCommand
from telegram.constants import ChatAction, ChatType
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from telegram.request import HTTPXRequest

# ১. এখানে তোমার বটের টোকেন বসাও (@BotFather থেকে নেওয়া) অথবা Environment Variable-এ BOT_TOKEN দাও
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()

# ২. দুইজন বট ওনারের টেলিগ্রাম User ID
OWNER_IDS = {8807433205, 7386811413}

# মূল API URL
API_URL = "https://zara-ai-by-riduu-shofi-codex.vercel.app/gem"

# AI-কে দেওয়া কাস্টম নির্দেশনা
SYSTEM_PROMPT = "(উত্তরগুলো ছোট দিবে কিন্তু বেশি ছোট না কথার ধরন অনুযায়ী দিবে আর কথাগুলো যেন বাস্তব মনে হয়)"

GROUPS_FILE = "active_groups.json"

# লগিং সেটআপ
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)


def load_active_groups() -> set[int]:
    if not os.path.exists(GROUPS_FILE):
        return set()
    try:
        with open(GROUPS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return {int(chat_id) for chat_id in data}
    except Exception as e:
        logging.warning(f"Failed to load {GROUPS_FILE}: {e}")
    return set()


def save_active_groups(groups: set[int]) -> None:
    try:
        with open(GROUPS_FILE, "w", encoding="utf-8") as f:
            json.dump(sorted(groups), f, indent=2)
    except Exception as e:
        logging.warning(f"Failed to save {GROUPS_FILE}: {e}")


active_groups: set[int] = load_active_groups()


# সাধারণ ইংরেজি অক্ষরকে ᴀʙᴄᴅ (Small Caps) ফন্টে রূপান্তর করার ফাংশন
def to_small_caps(text: str) -> str:
    normal = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    small_caps = "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ"
    trans_table = str.maketrans(normal, small_caps)
    return text.translate(trans_table)


# Render Web Service এর জন্য Flask অ্যাপ (Port বাইন্ডিং ও Uptime পিং এর জন্য)
web_app = Flask(__name__)


@web_app.route("/")
def home():
    return "🤖 ᴛᴇʟᴇɢʀᴀᴍ ᴀɪ ʙᴏᴛ ɪs ᴀʟɪᴠᴇ ᴀɴᴅ ʀᴜɴɴɪɴɢ!", 200


@web_app.route("/ping")
def ping():
    return "ᴘᴏɴɢ! ʙᴏᴛ ɪs ᴏɴ.", 200


def run_web_server():
    port = int(os.environ.get("PORT", 8080))
    web_app.run(host="0.0.0.0", port=port, use_reloader=False)


# উত্তরের শুরু থেকে "I'm riduu69x's Ai" অংশটি কেটে বাদ দেওয়ার ফাংশন
def clean_ai_prefix(reply_text: str) -> str:
    cleaned = re.sub(
        r"^\s*I['’]m\s+riduu69x['’]?s\s+Ai[,\s:.-]*",
        "",
        reply_text,
        flags=re.IGNORECASE,
    )
    return cleaned.lstrip()


# API থেকে 'reply' অংশটুকু এনে শুরুর অংশ কেটে পাঠানোর ফাংশন
def get_ai_response(query: str) -> str:
    try:
        full_prompt = f"{SYSTEM_PROMPT}\n\nUser: {query}"
        response = requests.get(API_URL, params={"text": full_prompt}, timeout=60)
        response.raise_for_status()

        data = response.json()
        if isinstance(data, dict) and "reply" in data:
            raw_reply = str(data["reply"])
            return clean_ai_prefix(raw_reply)

        return clean_ai_prefix(str(data))

    except Exception as e:
        return to_small_caps(f"sorry, failed to fetch response from api. error: {e}")


# বট চালু হওয়ার সময় '/' লিখলে অটো সাজেশন মেনু সেট করার ফাংশন
async def post_init(application: Application):
    commands = [
        BotCommand("start", "sᴛᴀʀᴛ ᴛʜᴇ ʙᴏᴛ"),
        BotCommand("ai", "ᴀsᴋ ᴀɪ ᴏʀ ᴄᴏɴᴛʀᴏʟ ɢʀᴏᴜᴘ ᴍᴏᴅᴇ"),
        BotCommand("on", "ᴇɴᴀʙʟᴇ ᴀᴜᴛᴏ ᴀɪ ɪɴ ɢʀᴏᴜᴘ (ᴏᴡɴᴇʀs)"),
        BotCommand("off", "ᴅɪsᴀʙʟᴇ ᴀᴜᴛᴏ ᴀɪ ɪɴ ɢʀᴏᴜᴘ (ᴏᴡɴᴇʀs)"),
    ]
    await application.bot.set_my_commands(commands)


# /start কমান্ড হ্যান্ডলার
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    msg = (
        f"👋 {to_small_caps('hello! i am an ai bot.')}\n\n"
        f"• {to_small_caps('in private chat, send any message directly for a reply.')}\n"
        f"• {to_small_caps('in groups, use')} `/ai` {to_small_caps('followed by your question.')}\n"
        f"• {to_small_caps('only bot owners can use')} `/ai on` / `/ai off` {to_small_caps('or')} `/on` / `/off` {to_small_caps('in groups.')}"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


# গ্রুপে অটো মোড চালু/বন্ধ করার কমন ফাংশন (শুধু দুইজন ওনারের জন্য)
async def toggle_group_ai(update: Update, mode: str):
    if not update.message or not update.effective_user:
        return

    chat_id = update.effective_chat.id
    chat_type = update.effective_chat.type
    user_id = update.effective_user.id

    if chat_type not in [ChatType.GROUP, ChatType.SUPERGROUP]:
        await update.message.reply_text(f"⚠️ {to_small_caps('this command is only for groups!')}")
        return

    if user_id not in OWNER_IDS:
        await update.message.reply_text(
            f"⛔ {to_small_caps('access denied! only bot owners can control group ai mode.')}"
        )
        return

    if mode == "on":
        active_groups.add(chat_id)
        save_active_groups(active_groups)
        await update.message.reply_text(
            f"✅ {to_small_caps('auto ai mode is now')} **{to_small_caps('enabled')}** {to_small_caps('in this group!')}",
            parse_mode="Markdown",
        )
    elif mode == "off":
        active_groups.discard(chat_id)
        save_active_groups(active_groups)
        await update.message.reply_text(
            f"❌ {to_small_caps('auto ai mode is now')} **{to_small_caps('disabled')}** {to_small_caps('in this group! use')} `/ai` {to_small_caps('to talk to me.')}",
            parse_mode="Markdown",
        )


# /on কমান্ড হ্যান্ডলার
async def on_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await toggle_group_ai(update, "on")


# /off কমান্ড হ্যান্ডলার
async def off_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await toggle_group_ai(update, "off")


# /ai কমান্ড হ্যান্ডলার
async def ai_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return

    chat_id = update.effective_chat.id
    args = context.args

    if not args:
        msg = (
            f"📌 {to_small_caps('usage guide:')}\n"
            f"`/ai {to_small_caps('your question')}`\n"
            f"`/on` {to_small_caps('or')} `/off` {to_small_caps('(owners only in group)')}"
        )
        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    first_arg = args[0].lower()

    if first_arg in ["on", "off"] and len(args) == 1:
        await toggle_group_ai(update, first_arg)
        return

    text = " ".join(args).strip()

    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    reply = get_ai_response(text)
    await send_long_message(update, reply)


# সাধারণ টেক্সট মেসেজ হ্যান্ডলার
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return

    if update.effective_user and update.effective_user.is_bot:
        return

    chat_id = update.effective_chat.id
    chat_type = update.effective_chat.type
    user_text = update.message.text

    if chat_type == ChatType.PRIVATE:
        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
        reply = get_ai_response(user_text)
        await send_long_message(update, reply)

    elif chat_type in [ChatType.GROUP, ChatType.SUPERGROUP]:
        if chat_id in active_groups:
            await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
            reply = get_ai_response(user_text)
            await send_long_message(update, reply)


# টেলিগ্রামের ৪০৯৬ ক্যারেক্টারের লিমিট এড়াতে বড় উত্তর ভেঙে সম্পূর্ণ পাঠানোর ফাংশন
async def send_long_message(update: Update, text: str):
    if not text:
        return
    max_length = 4096
    if len(text) <= max_length:
        await update.message.reply_text(text)
    else:
        for i in range(0, len(text), max_length):
            await update.message.reply_text(text[i : i + max_length])


# মেইন ফাংশন
def main():
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())

    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN সেট করা হয়নি! Environment Variable বা BOT_TOKEN-এ টোকেন বসাও।")

    # ব্যাকগ্রাউন্ড থ্রেডে Flask ওয়েব সার্ভার চালু করা
    threading.Thread(target=run_web_server, daemon=True).start()

    request = HTTPXRequest(
        connect_timeout=30.0,
        read_timeout=30.0,
        write_timeout=30.0,
        pool_timeout=30.0,
    )

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .request(request)
        .post_init(post_init)
        .build()
    )

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("ai", ai_command))
    app.add_handler(CommandHandler("on", on_command))
    app.add_handler(CommandHandler("off", off_command))
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))

    print("ʙᴏᴛ ᴀɴᴅ ᴡᴇʙ sᴇʀᴠᴇʀ sᴛᴀʀᴛᴇᴅ...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
