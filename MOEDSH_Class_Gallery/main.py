import asyncio
import logging
import os
from datetime import datetime, timezone
from dotenv import load_dotenv
import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.context import FSMContext

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
DB_PATH = os.getenv("DB_PATH", "class_gallery.db")
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("moedsh-gallery")
dp = Dispatcher()

CATEGORIES = ["عمومی", "فعالیت‌های صنفی", "محافل و برنامه‌ها", "درس و آموزش", "یادگاری‌ها"]

class Upload(StatesGroup):
    category = State()
    caption = State()

class Search(StatesGroup):
    query = State()

def kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)

def home_keyboard(is_admin=False):
    rows = [
        [InlineKeyboardButton(text="🖼 مشاهده گالری", callback_data="gallery:0")],
        [InlineKeyboardButton(text="🔎 جستجوی عکس", callback_data="search")],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton(text="➕ نشر عکس جدید", callback_data="upload")])
        rows.append([InlineKeyboardButton(text="👥 درخواست‌های عضویت", callback_data="requests")])
    return kb(rows)

def category_keyboard():
    return kb([[InlineKeyboardButton(text=c, callback_data=f"cat:0:{i}")] for i, c in enumerate(CATEGORIES)] +
              [[InlineKeyboardButton(text="↩️ منوی اصلی", callback_data="home")]])

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY, full_name TEXT, username TEXT,
            status TEXT NOT NULL DEFAULT 'pending', joined_at TEXT NOT NULL)""")
        await db.execute("""CREATE TABLE IF NOT EXISTS photos(
            id INTEGER PRIMARY KEY AUTOINCREMENT, file_id TEXT NOT NULL,
            category TEXT NOT NULL, caption TEXT, uploader INTEGER NOT NULL,
            created_at TEXT NOT NULL)""")
        await db.commit()

async def get_status(uid):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT status FROM users WHERE user_id=?", (uid,))
        row = await cur.fetchone()
        return row[0] if row else None

async def is_admin(uid):
    return uid in ADMIN_IDS

async def notify_admins(bot, text, markup=None):
    for admin in ADMIN_IDS:
        try:
            await bot.send_message(admin, text, reply_markup=markup)
        except Exception:
            log.exception("Could not notify admin %s", admin)

@dp.message(CommandStart())
async def start(message: Message):
    uid = message.from_user.id
    if await is_admin(uid):
        await message.answer("مدیر گرامی، به مدیریت گالری MOEDSH خوش آمدید.", reply_markup=home_keyboard(True))
        return
    status = await get_status(uid)
    if status == "approved":
        await message.answer("به گالری عکس‌های صنف خوش آمدید.", reply_markup=home_keyboard())
        return
    if status == "pending":
        await message.answer("درخواست عضویت شما ثبت شده و در انتظار تأیید مدیر است.")
        return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""INSERT INTO users(user_id,full_name,username,status,joined_at)
          VALUES(?,?,?,'pending',?) ON CONFLICT(user_id) DO UPDATE SET
          full_name=excluded.full_name, username=excluded.username, status='pending'""",
          (uid, message.from_user.full_name, message.from_user.username,
           datetime.now(timezone.utc).isoformat()))
        await db.commit()
    await message.answer("درخواست عضویت شما برای مدیران فرستاده شد. پس از تأیید می‌توانید عکس‌ها را ببینید.")
    markup = kb([
        [InlineKeyboardButton(text="✅ تأیید عضویت", callback_data=f"approve:{uid}")],
        [InlineKeyboardButton(text="❌ رد درخواست", callback_data=f"reject:{uid}")]
    ])
    await notify_admins(message.bot,
        f"درخواست عضویت جدید\nنام: {message.from_user.full_name}\nشناسه: {uid}\nنام کاربری: @{message.from_user.username or 'ندارد'}",
        markup)

@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer("برای عضویت /start را بزنید. پس از تأیید مدیر، از منوی گالری برای دیدن عکس‌ها استفاده کنید.")

@dp.callback_query(F.data == "home")
async def home(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("منوی اصلی گالری:", reply_markup=home_keyboard(await is_admin(call.from_user.id)))
    await call.answer()

@dp.callback_query(F.data.startswith("approve:"))
async def approve(call: CallbackQuery):
    if not await is_admin(call.from_user.id):
        return await call.answer("اجازه دسترسی ندارید.", show_alert=True)
    uid = int(call.data.split(":")[1])
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET status='approved' WHERE user_id=?", (uid,))
        await db.commit()
    try:
        await call.bot.send_message(uid, "✅ عضویت شما تأیید شد. اکنون می‌توانید از گالری استفاده کنید.", reply_markup=home_keyboard())
    except Exception:
        pass
    await call.message.edit_text(f"عضویت کاربر {uid} تأیید شد.")
    await call.answer("تأیید شد.")

@dp.callback_query(F.data.startswith("reject:"))
async def reject(call: CallbackQuery):
    if not await is_admin(call.from_user.id):
        return await call.answer("اجازه دسترسی ندارید.", show_alert=True)
    uid = int(call.data.split(":")[1])
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET status='rejected' WHERE user_id=?", (uid,))
        await db.commit()
    try:
        await call.bot.send_message(uid, "درخواست عضویت شما فعلاً تأیید نشد.")
    except Exception:
        pass
    await call.message.edit_text(f"درخواست کاربر {uid} رد شد.")
    await call.answer("انجام شد.")

@dp.callback_query(F.data == "requests")
async def requests(call: CallbackQuery):
    if not await is_admin(call.from_user.id):
        return await call.answer("اجازه دسترسی ندارید.", show_alert=True)
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT user_id,full_name,username FROM users WHERE status='pending' ORDER BY joined_at")
        rows = await cur.fetchall()
    if not rows:
        await call.message.edit_text("درخواست تأییدنشده‌ای وجود ندارد.", reply_markup=home_keyboard(True))
    else:
        for uid, name, username in rows[:30]:
            await call.message.answer(f"{name or 'بدون نام'} | @{username or 'ندارد'} | {uid}",
                reply_markup=kb([[InlineKeyboardButton(text="✅ تأیید", callback_data=f"approve:{uid}"),
                                  InlineKeyboardButton(text="❌ رد", callback_data=f"reject:{uid}")]]))
        await call.message.edit_text("فهرست درخواست‌ها:", reply_markup=home_keyboard(True))
    await call.answer()

@dp.callback_query(F.data.startswith("gallery:"))
async def gallery(call: CallbackQuery):
    if not (await is_admin(call.from_user.id) or await get_status(call.from_user.id) == "approved"):
        return await call.answer("ابتدا باید عضویت شما تأیید شود.", show_alert=True)
    await call.message.edit_text("یک دسته‌بندی را انتخاب کنید:", reply_markup=category_keyboard())
    await call.answer()

@dp.callback_query(F.data.startswith("cat:"))
async def category(call: CallbackQuery):
    if not (await is_admin(call.from_user.id) or await get_status(call.from_user.id) == "approved"):
        return await call.answer("دسترسی ندارید.", show_alert=True)
    _, page_s, idx_s = call.data.split(":")
    idx = int(idx_s)
    if idx >= len(CATEGORIES):
        return await call.answer()
    cat = CATEGORIES[idx]
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT id,file_id,caption FROM photos WHERE category=? ORDER BY id DESC LIMIT 20", (cat,))
        photos = await cur.fetchall()
    await call.message.edit_text(f"دسته: {cat}\nتعداد عکس‌های نمایش‌داده‌شده: {len(photos)}")
    if not photos:
        await call.message.answer("در این دسته هنوز عکسی نشر نشده.")
    for pid, file_id, caption in photos:
        buttons = []
        if await is_admin(call.from_user.id):
            buttons.append([InlineKeyboardButton(text="🗑 حذف عکس", callback_data=f"delete:{pid}")])
        await call.message.answer_photo(file_id, caption=(caption or cat), reply_markup=kb(buttons) if buttons else None)
    await call.message.answer("برای بازگشت:", reply_markup=home_keyboard(await is_admin(call.from_user.id)))
    await call.answer()

@dp.callback_query(F.data == "upload")
async def upload_start(call: CallbackQuery, state: FSMContext):
    if not await is_admin(call.from_user.id):
        return await call.answer("فقط مدیران می‌توانند عکس نشر کنند.", show_alert=True)
    await state.set_state(Upload.category)
    rows = [[InlineKeyboardButton(text=c, callback_data=f"upcat:{i}")] for i,c in enumerate(CATEGORIES)]
    await call.message.answer("دسته‌بندی عکس را انتخاب کنید:", reply_markup=kb(rows))
    await call.answer()

@dp.callback_query(F.data.startswith("upcat:"))
async def upload_category(call: CallbackQuery, state: FSMContext):
    if not await is_admin(call.from_user.id):
        return await call.answer("اجازه دسترسی ندارید.", show_alert=True)
    idx = int(call.data.split(":")[1])
    await state.update_data(category=CATEGORIES[idx])
    await state.set_state(Upload.caption)
    await call.message.answer("اکنون عکس را همراه با توضیح کوتاه بفرستید. اگر توضیح نمی‌خواهید، فقط عکس را ارسال کنید.")
    await call.answer()

@dp.message(Upload.caption, F.photo)
async def receive_photo(message: Message, state: FSMContext):
    if not await is_admin(message.from_user.id):
        return
    data = await state.get_data()
    caption = message.caption or ""
    file_id = message.photo[-1].file_id
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("INSERT INTO photos(file_id,category,caption,uploader,created_at) VALUES(?,?,?,?,?)",
            (file_id, data.get("category", CATEGORIES[0]), caption, message.from_user.id, datetime.now(timezone.utc).isoformat()))
        photo_id = cur.lastrowid
        await db.commit()
        cur = await db.execute("SELECT user_id FROM users WHERE status='approved'")
        recipients = [r[0] for r in await cur.fetchall()]
    await state.clear()
    await message.answer(f"✅ عکس ثبت شد. شناسه عکس: {photo_id}\nبرای نشر عکس دیگر، گزینه نشر عکس جدید را بزنید.", reply_markup=home_keyboard(True))
    for uid in recipients:
        try:
            await message.bot.send_photo(uid, file_id, caption=f"📸 {data.get('category')}\n{caption}".strip())
        except Exception:
            log.warning("Broadcast failed for user %s", uid)

@dp.message(Upload.caption)
async def wrong_upload(message: Message):
    await message.answer("لطفاً عکس را به‌صورت Photo ارسال کنید؛ نه فایل یا متن.")

@dp.callback_query(F.data.startswith("delete:"))
async def delete_photo(call: CallbackQuery):
    if not await is_admin(call.from_user.id):
        return await call.answer("اجازه دسترسی ندارید.", show_alert=True)
    pid = int(call.data.split(":")[1])
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM photos WHERE id=?", (pid,))
        await db.commit()
    await call.message.edit_caption((call.message.caption or "") + "\n\n🗑 از گالری حذف شد.")
    await call.answer("عکس حذف شد.")

@dp.callback_query(F.data == "search")
async def search_start(call: CallbackQuery, state: FSMContext):
    if not (await is_admin(call.from_user.id) or await get_status(call.from_user.id) == "approved"):
        return await call.answer("عضویت شما هنوز تأیید نشده است.", show_alert=True)
    await state.set_state(Search.query)
    await call.message.answer("کلمه یا بخشی از توضیح عکس را بنویسید:")
    await call.answer()

@dp.message(Search.query, F.text)
async def search_photos(message: Message, state: FSMContext):
    query = message.text.strip()
    await state.clear()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT id,file_id,category,caption FROM photos WHERE caption LIKE ? OR category LIKE ? ORDER BY id DESC LIMIT 15",
            (f"%{query}%", f"%{query}%"))
        rows = await cur.fetchall()
    if not rows:
        return await message.answer("عکسی با این عبارت پیدا نشد.", reply_markup=home_keyboard(await is_admin(message.from_user.id)))
    for pid, file_id, cat, caption in rows:
        buttons = [[InlineKeyboardButton(text="🗑 حذف عکس", callback_data=f"delete:{pid}")]] if await is_admin(message.from_user.id) else []
        await message.answer_photo(file_id, caption=f"{cat}\n{caption or ''}", reply_markup=kb(buttons) if buttons else None)
    await message.answer("پایان نتایج.", reply_markup=home_keyboard(await is_admin(message.from_user.id)))

async def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing. Set it in the hosting service environment variables.")
    if not ADMIN_IDS:
        raise RuntimeError("ADMIN_IDS is missing. Add at least one Telegram numeric user ID.")
    await init_db()
    bot = Bot(TOKEN)
    try:
        log.info("MOEDSH Class Gallery is running.")
        await dp.start_polling(bot)
    finally:
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
