import asyncio
import sqlite3
import datetime
import io
import pickle
import os

from aiogram import Bot, Dispatcher, types, F
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

import gspread
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

from config.settings import (
    TELEGRAM_TOKEN, ADMIN_ID,
    SHEET_ID, DRIVE_ROOT_FOLDER_ID, GOOGLE_CREDENTIALS_FILE, MANAGER_EMAIL
)
from config.brand import BRAND, SHOP_ITEMS, TASKS, TEXTS, LECTURERS, LEVELS, MANAGER_ID, SCHOOL_SUBJECT

# ════════════════════════════════════════════════════════════
bot = Bot(token=TELEGRAM_TOKEN)
dp  = Dispatcher()

# ── FSM States ───────────────────────────────────────────────
class HWState(StatesGroup):
    waiting_file = State()

class AddStudentState(StatesGroup):
    waiting_fullname  = State()
    waiting_username  = State()
    waiting_level     = State()
    waiting_lecturer  = State()
    waiting_lang      = State()

class EditStudentState(StatesGroup):
    waiting_new_contact = State()

# ── Google API ───────────────────────────────────────────────
SCOPES = [
    'https://spreadsheets.google.com/feeds',
    'https://www.googleapis.com/auth/drive',
    'https://www.googleapis.com/auth/spreadsheets',
]

USER_TOKEN_FILE = 'config/user_token.pickle'

# Сервисный аккаунт — для Sheets и создания папок
try:
    sa_creds     = Credentials.from_service_account_file(GOOGLE_CREDENTIALS_FILE, scopes=SCOPES)
    gs_client    = gspread.authorize(sa_creds)
    drive_svc    = build('drive', 'v3', credentials=sa_creds)
    spreadsheet  = gs_client.open_by_key(SHEET_ID)
    ws_students  = spreadsheet.worksheet("Студенты")
    ws_hw        = spreadsheet.worksheet("ДЗ")
    GOOGLE_OK    = True
    print("✅ Google Sheets/Drive (service account) подключён")
except Exception as e:
    GOOGLE_OK = False
    print(f"⚠️ Google service account недоступен: {e}")

# OAuth пользователь — для загрузки файлов в Drive
try:
    with open(USER_TOKEN_FILE, 'rb') as f:
        user_creds = pickle.load(f)
    user_drive_svc = build('drive', 'v3', credentials=user_creds)
    OAUTH_OK = True
    print("✅ Google Drive (OAuth user) подключён — загрузка файлов работает")
except Exception as e:
    user_drive_svc = None
    OAUTH_OK = False
    print(f"⚠️ OAuth токен не найден: {e}")
    print("   Запусти authorize_drive.py для авторизации")


# ════════════════════════════════════════════════════════════
# БАЗА ДАННЫХ
# ════════════════════════════════════════════════════════════

def init_db():
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()

    # Студенты
    c.execute('''CREATE TABLE IF NOT EXISTS students (
        user_id     INTEGER PRIMARY KEY,
        username    TEXT    DEFAULT "",
        full_name   TEXT    DEFAULT "",
        lead_id     TEXT    DEFAULT "",
        lang        TEXT    DEFAULT "ru",
        level       TEXT    DEFAULT "A1",
        lecturer_id INTEGER DEFAULT 0,
        balance     INTEGER DEFAULT 0,
        streak      INTEGER DEFAULT 0,
        last_daily  TEXT    DEFAULT "",
        drive_folder_id TEXT DEFAULT "",
        tg_contact  TEXT    DEFAULT "",
        created_at  TEXT    DEFAULT CURRENT_TIMESTAMP
    )''')

    # Миграция — добавляем tg_contact если нет
    existing = [r[1] for r in c.execute("PRAGMA table_info(students)")]
    if "tg_contact" not in existing:
        c.execute('ALTER TABLE students ADD COLUMN tg_contact TEXT DEFAULT ""')
        print("✅ Миграция: +tg_contact")

    # Транзакции
    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id     INTEGER,
        full_name   TEXT,
        item        TEXT,
        amount      INTEGER,
        timestamp   TEXT
    )''')

    # Домашние задания
    c.execute('''CREATE TABLE IF NOT EXISTS homeworks (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id   INTEGER,
        full_name    TEXT,
        lecturer_id  INTEGER,
        level        TEXT,
        file_id      TEXT,
        file_name    TEXT,
        drive_url    TEXT    DEFAULT "",
        status       TEXT    DEFAULT "pending",
        reward       INTEGER DEFAULT 0,
        timestamp    TEXT
    )''')

    conn.commit()
    conn.close()


# ── Helpers ──────────────────────────────────────────────────

def get_student(user_id):
    conn = sqlite3.connect('school.db')
    conn.row_factory = sqlite3.Row   # именованный доступ к колонкам
    c    = conn.cursor()
    c.execute('SELECT * FROM students WHERE user_id = ?', (user_id,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None

def get_lang(user_id):
    """Язык интерфейса пользователя"""
    s = get_student(user_id)
    return s["lang"] if s else "ru"

def t(user_id, key, **kwargs):
    """Получить текст на языке пользователя"""
    lang = get_lang(user_id)
    text = TEXTS[lang].get(key, TEXTS["ru"].get(key, ""))
    return text.format(**kwargs) if kwargs else text

def get_balance(user_id):
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('SELECT balance FROM students WHERE user_id = ?', (user_id,))
    r = c.fetchone()
    conn.close()
    return r[0] if r else 0

def update_balance(user_id, amount):
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('UPDATE students SET balance = balance + ? WHERE user_id = ?', (amount, user_id))
    conn.commit()
    conn.close()

def get_user_rank(user_id):
    bal  = get_balance(user_id)
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('SELECT COUNT(*) FROM students WHERE balance > ?', (bal,))
    rank = c.fetchone()[0] + 1
    conn.close()
    return rank

def get_level_name(balance):
    level = BRAND["levels"][0]["name"]
    for lvl in BRAND["levels"]:
        if balance >= lvl["min"]:
            level = lvl["name"]
    return level

def is_lecturer(user_id):
    return user_id in LECTURERS

def is_manager(user_id):
    return user_id == MANAGER_ID

def next_lead_id():
    """Генерируем следующий номер лида: #001, #002..."""
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('SELECT COUNT(*) FROM students')
    n = c.fetchone()[0] + 1
    conn.close()
    return f"#{n:03d}"


# ── Google Drive ─────────────────────────────────────────────

def get_or_create_folder(name, parent_id, share=False):
    """
    Ищет папку в Google Drive.
    Если не найдена — создаёт НО сразу передаёт ownership менеджеру.
    Так папки будут принадлежать менеджеру, а не сервисному аккаунту.
    """
    if not GOOGLE_OK:
        return None
    try:
        query = (f"name='{name}' and mimeType='application/vnd.google-apps.folder' "
                 f"and '{parent_id}' in parents and trashed=false")
        results = drive_svc.files().list(
            q=query, fields="files(id,name)",
            supportsAllDrives=True, includeItemsFromAllDrives=True
        ).execute()
        files = results.get('files', [])
        if files:
            return files[0]['id']

        # Создаём папку
        meta = {
            'name':     name,
            'mimeType': 'application/vnd.google-apps.folder',
            'parents':  [parent_id]
        }
        folder    = drive_svc.files().create(
            body=meta, fields='id',
            supportsAllDrives=True
        ).execute()
        folder_id = folder['id']

        # Сразу даём менеджеру права владельца
        if MANAGER_EMAIL:
            try:
                drive_svc.permissions().create(
                    fileId=folder_id,
                    body={"type": "user", "role": "owner", "emailAddress": MANAGER_EMAIL},
                    transferOwnership=True,
                    supportsAllDrives=True,
                    sendNotificationEmail=False,
                ).execute()
            except Exception as e:
                # Если не получилось сделать owner — хотя бы editor
                try:
                    drive_svc.permissions().create(
                        fileId=folder_id,
                        body={"type": "user", "role": "writer", "emailAddress": MANAGER_EMAIL},
                        supportsAllDrives=True,
                        sendNotificationEmail=False,
                    ).execute()
                except Exception as e2:
                    print(f"Share error: {e2}")

        return folder_id
    except Exception as e:
        print(f"Drive folder error: {e}")
        return None

def create_student_folder(full_name, level, lecturer_name, lead_id):
    """
    Создаёт структуру папок:
    Root / Čeština / A1 / Лектор / Иван Иванов #001 /
    Папка студента шарится с менеджером — видна в его Drive.
    """
    if not GOOGLE_OK or not DRIVE_ROOT_FOLDER_ID:
        return None
    try:
        lang_folder     = get_or_create_folder(SCHOOL_SUBJECT, DRIVE_ROOT_FOLDER_ID)
        level_folder    = get_or_create_folder(level,          lang_folder)
        lecturer_folder = get_or_create_folder(lecturer_name,  level_folder)
        # share=True — только папку студента шарим с менеджером
        student_folder  = get_or_create_folder(
            f"{full_name} {lead_id}", lecturer_folder, share=True
        )
        return student_folder
    except Exception as e:
        print(f"Create folder error: {e}")
        return None

def upload_homework_to_drive(file_bytes, file_name, folder_id, mime_type="application/octet-stream"):
    """
    Загружает файл через OAuth (от имени владельца аккаунта).
    Файл сразу появляется в твоём Drive как твой файл.
    """
    if not OAUTH_OK or not folder_id:
        print(f"Upload skipped: OAUTH_OK={OAUTH_OK}, folder_id={bool(folder_id)}")
        return None
    try:
        media  = MediaIoBaseUpload(io.BytesIO(file_bytes), mimetype=mime_type, resumable=True)
        meta   = {'name': file_name, 'parents': [folder_id]}
        result = user_drive_svc.files().create(
            body=meta,
            media_body=media,
            fields='id,webViewLink'
        ).execute()
        return result.get('webViewLink', '')
    except Exception as e:
        print(f"Upload error: {e}")
        return None


# ── Google Sheets ────────────────────────────────────────────

def sheets_add_student(lead_id, full_name, lang, level, lecturer_name, drive_url=""):
    if not GOOGLE_OK:
        return
    try:
        ws_students.append_row([
            lead_id, full_name, lang.upper(), level,
            lecturer_name, 0, 0, drive_url,
            datetime.datetime.now().strftime("%Y-%m-%d")
        ])
    except Exception as e:
        print(f"Sheets add student error: {e}")

def sheets_update_balance(user_id, new_balance):
    if not GOOGLE_OK:
        return
    try:
        conn = sqlite3.connect('school.db')
        c    = conn.cursor()
        c.execute('SELECT lead_id FROM students WHERE user_id = ?', (user_id,))
        row = c.fetchone()
        conn.close()
        if not row:
            return
        lead_id = row[0]
        cell = ws_students.find(lead_id)
        if cell:
            ws_students.update_cell(cell.row, 6, new_balance)  # колонка F = баланс
    except Exception as e:
        print(f"Sheets balance error: {e}")

def sheets_add_hw(lead_id, full_name, level, lecturer_name, file_name, drive_url, status, reward):
    if not GOOGLE_OK:
        return
    try:
        ws_hw.append_row([
            datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            lead_id, full_name, level, lecturer_name,
            file_name, drive_url, status, reward
        ])
    except Exception as e:
        print(f"Sheets HW error: {e}")


# ════════════════════════════════════════════════════════════
# КЛАВИАТУРЫ
# ════════════════════════════════════════════════════════════

def lang_keyboard():
    """Кнопки выбора языка при старте"""
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🇷🇺 Русский",    callback_data="lang_ru"),
        InlineKeyboardButton(text="🇺🇦 Українська", callback_data="lang_ua"),
        InlineKeyboardButton(text="🇬🇧 English",    callback_data="lang_en"),
    ]])

def main_menu(user_id):
    """Главное меню на языке пользователя"""
    lang = get_lang(user_id)
    tx   = TEXTS[lang]
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=tx["balance"]),  KeyboardButton(text=tx["shop"])],
            [KeyboardButton(text=tx["ranking"]),  KeyboardButton(text=tx["my_stats"])],
            [KeyboardButton(text=tx["send_hw"])],
        ],
        resize_keyboard=True
    )

def lecturer_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="👥 Мои студенты"),   KeyboardButton(text="📋 Ожидают проверки")],
            [KeyboardButton(text="📊 Статистика группы")],
        ],
        resize_keyboard=True
    )

def manager_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="➕ Добавить студента"), KeyboardButton(text="📊 Общая статистика")],
            [KeyboardButton(text="👥 Все студенты"),      KeyboardButton(text="📤 Экспорт в Sheets")],
        ],
        resize_keyboard=True
    )

def levels_keyboard():
    builder = InlineKeyboardBuilder()
    for lvl in LEVELS:
        builder.button(text=lvl, callback_data=f"set_level_{lvl}")
    builder.adjust(4)
    return builder.as_markup()

def lecturers_keyboard():
    builder = InlineKeyboardBuilder()
    for lid, info in LECTURERS.items():
        builder.button(text=info["name"], callback_data=f"set_lect_{lid}")
    builder.adjust(2)
    return builder.as_markup()

def reg_lang_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="🇷🇺 RU", callback_data="set_lang_ru")
    builder.button(text="🇺🇦 UA", callback_data="set_lang_ua")
    builder.button(text="🇬🇧 EN", callback_data="set_lang_en")
    return builder.as_markup()


# ════════════════════════════════════════════════════════════
# СТАРТ — выбор языка
# ════════════════════════════════════════════════════════════

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    init_db()
    user_id  = message.from_user.id
    username = (message.from_user.username or "").lower()

    # Лектор
    if is_lecturer(user_id):
        name = LECTURERS[user_id]["name"]
        await message.answer(
            f"👨‍🏫 <b>Добро пожаловать, {name}!</b>\n"
            f"Это панель лектора Simple Languages School.",
            reply_markup=lecturer_menu(), parse_mode="HTML"
        )
        return

    # Менеджер
    if is_manager(user_id):
        await message.answer(
            "👑 <b>Панель менеджера</b>\nSimple Languages School",
            reply_markup=manager_menu(), parse_mode="HTML"
        )
        return

    # Студент уже привязан по user_id
    if get_student(user_id):
        await message.answer(
            t(user_id, "welcome"),
            reply_markup=main_menu(user_id), parse_mode="HTML"
        )
        return

    conn   = sqlite3.connect('school.db')
    c      = conn.cursor()
    found_temp_id = None

    # СПОСОБ 1: Deep link — /start lead_001
    # Самый надёжный способ — студент кликает по персональной ссылке
    args = message.text.split()
    if len(args) > 1 and args[1].startswith("lead_"):
        lead_id = args[1].replace("lead_", "").replace("_", "#", 1)
        # lead_001 → #001
        lead_id = "#" + args[1].replace("lead_", "")
        c.execute('SELECT user_id FROM students WHERE lead_id=? AND user_id > 1700000000',
                  (lead_id,))
        row = c.fetchone()
        if row:
            found_temp_id = row[0]

    # СПОСОБ 2: Поиск по username (если есть)
    if not found_temp_id and username:
        c.execute('''SELECT user_id FROM students
                     WHERE (lower(tg_contact) = ? OR lower(tg_contact) = ?)
                     AND user_id > 1700000000''',
                  (username, f"@{username}"))
        row = c.fetchone()
        if row:
            found_temp_id = row[0]

    if found_temp_id:
        # Привязываем реальный Telegram ID
        c.execute('UPDATE students SET user_id=?, username=? WHERE user_id=?',
                  (user_id, username, found_temp_id))
        conn.commit()
        conn.close()
        await message.answer(
            "👋 <b>Simple Languages School</b>\n\nВыбери язык / Оберіть мову / Choose language:",
            reply_markup=lang_keyboard(), parse_mode="HTML"
        )
        return

    conn.close()
    await message.answer(
        "⚠️ <b>Ты ещё не зарегистрирован.</b>\n\n"
        "Обратись к менеджеру — он пришлёт тебе персональную ссылку для входа.",
        parse_mode="HTML"
    )


@dp.callback_query(F.data.startswith("lang_"))
async def cb_choose_lang(callback: types.CallbackQuery):
    """Пользователь выбрал язык — проверяем зарегистрирован ли он"""
    lang    = callback.data.replace("lang_", "")
    user_id = callback.from_user.id

    # Сохраняем язык если студент уже есть
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('UPDATE students SET lang = ? WHERE user_id = ?', (lang, user_id))
    conn.commit()
    conn.close()

    student = get_student(user_id)
    if student:
        await callback.message.edit_text(
            TEXTS[lang]["welcome"], parse_mode="HTML"
        )
        await callback.message.answer("👇", reply_markup=main_menu(user_id))
    else:
        # Не зарегистрирован — сообщаем
        await callback.message.edit_text(
            TEXTS[lang]["not_registered"], parse_mode="HTML"
        )


# ════════════════════════════════════════════════════════════
# СТУДЕНТ — основные команды
# ════════════════════════════════════════════════════════════

# Все возможные тексты кнопок на трёх языках — точно совпадают с TEXTS в brand.py
_BALANCE_TEXTS = ["💰 Баланс", "💰 Balance"]
_SHOP_TEXTS    = ["🛒 Магазин", "🛒 Shop"]
_RANK_TEXTS    = ["🏆 Рейтинг", "🏆 Ranking"]
_STATS_TEXTS   = ["📊 Статистика", "📊 Stats"]
_HW_TEXTS      = ["📤 Сдать ДЗ", "📤 Здати ДЗ", "📤 Submit HW"]

@dp.message(F.text.in_(_BALANCE_TEXTS))
async def btn_balance(message: types.Message):
    user_id = message.from_user.id
    if is_manager(user_id) or is_lecturer(user_id):
        return
    if not get_student(user_id):
        await message.answer(t(user_id, "not_registered"))
        return
    bal   = get_balance(user_id)
    rank  = get_user_rank(user_id)
    level = get_level_name(bal)
    await message.answer(
        t(user_id, "balance_msg", bal=bal, level=level, rank=rank),
        parse_mode="HTML"
    )

@dp.message(F.text.in_(_SHOP_TEXTS))
async def btn_shop(message: types.Message):
    user_id = message.from_user.id
    if is_manager(user_id) or is_lecturer(user_id):
        return
    lang    = get_lang(user_id)
    bal     = get_balance(user_id)
    builder = InlineKeyboardBuilder()
    for item in SHOP_ITEMS:
        name = item["name"][lang]
        builder.row(InlineKeyboardButton(
            text=f"{name}  ({item['price']} ⭐)",
            callback_data=f"buy_{item['id']}"
        ))
    await message.answer(
        t(user_id, "shop_title", bal=bal),
        reply_markup=builder.as_markup(), parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("buy_"))
async def cb_buy(callback: types.CallbackQuery):
    item_id = callback.data.replace("buy_", "")
    item    = next((i for i in SHOP_ITEMS if i["id"] == item_id), None)
    if not item:
        return
    user_id = callback.from_user.id
    lang    = get_lang(user_id)
    bal     = get_balance(user_id)
    if bal >= item["price"]:
        update_balance(user_id, -item["price"])
        new_bal = get_balance(user_id)
        sheets_update_balance(user_id, new_bal)
        await callback.message.edit_text(
            t(user_id, "bought", item=item["name"][lang], bal=new_bal),
            parse_mode="HTML"
        )
        try:
            await bot.send_message(
                MANAGER_ID,
                f"🛒 <b>Покупка!</b>\n"
                f"👤 {callback.from_user.full_name}\n"
                f"🎁 {item['name']['ru']}\n"
                f"💰 -{item['price']} ⭐",
                parse_mode="HTML"
            )
        except Exception:
            pass
    else:
        needed = item["price"] - bal
        await callback.answer(t(user_id, "not_enough", n=needed), show_alert=True)

@dp.message(F.text.in_(_RANK_TEXTS))
async def btn_ranking(message: types.Message):
    user_id = message.from_user.id
    if is_manager(user_id) or is_lecturer(user_id):
        return
    conn    = sqlite3.connect('school.db')
    c       = conn.cursor()
    c.execute('SELECT full_name, balance FROM students ORDER BY balance DESC LIMIT 5')
    leaders = c.fetchall()
    conn.close()
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    text   = t(user_id, "top_title")
    for place, (name, bal) in enumerate(leaders, 1):
        text += f"{medals.get(place, f'{place}.')} {name} — <b>{bal} ⭐</b>\n"
    rank  = get_user_rank(user_id)
    bal   = get_balance(user_id)
    level = get_level_name(bal)
    text += t(user_id, "my_place", rank=rank, level=level, bal=bal)
    await message.answer(text, parse_mode="HTML")

@dp.message(F.text.in_(_STATS_TEXTS))
async def btn_stats(message: types.Message):
    user_id = message.from_user.id
    if is_manager(user_id) or is_lecturer(user_id):
        return
    student = get_student(user_id)
    if not student:
        await message.answer(t(user_id, "not_registered"))
        return
    # student columns: user_id,username,full_name,lead_id,lang,level,lecturer_id,balance,streak,...
    full_name   = student["full_name"]
    lead_id     = student["lead_id"]
    eng_level   = student["level"]
    lecturer_id = student["lecturer_id"]
    bal         = student["balance"]
    streak      = student["streak"]
    lect_name   = LECTURERS.get(lecturer_id, {}).get("name", "—")
    rank        = get_user_rank(user_id)
    level       = get_level_name(bal)

    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('SELECT COUNT(*) FROM homeworks WHERE student_id = ?', (user_id,))
    hw_count = c.fetchone()[0]
    conn.close()

    await message.answer(
        f"📊 <b>{full_name}</b>  {lead_id}\n\n"
        f"🎯 Уровень: <b>{eng_level}</b>  ·  {level}\n"
        f"👨‍🏫 Лектор: <b>{lect_name}</b>\n"
        f"💰 Баланс: <b>{bal} ⭐</b>\n"
        f"🏆 Место: <b>#{rank}</b>\n"
        f"🔥 Streak: <b>{streak} дней</b>\n"
        f"📝 Сдано ДЗ: <b>{hw_count}</b>",
        parse_mode="HTML"
    )

@dp.message(Command("daily"))
async def cmd_daily(message: types.Message):
    user_id = message.from_user.id
    if not get_student(user_id):
        await message.answer(t(user_id, "not_registered"))
        return
    today = datetime.date.today().isoformat()
    conn  = sqlite3.connect('school.db')
    c     = conn.cursor()
    c.execute('SELECT last_daily, streak FROM students WHERE user_id = ?', (user_id,))
    row        = c.fetchone()
    last_daily = row[0] if row else ""
    streak     = row[1] if row else 0
    if last_daily == today:
        await message.answer(t(user_id, "daily_done", streak=streak), parse_mode="HTML")
        conn.close()
        return
    yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    streak    = streak + 1 if last_daily == yesterday else 1
    reward    = BRAND["daily_reward"]
    bonus     = BRAND["daily_streak_bonus"] if streak % 7 == 0 else 0
    update_balance(user_id, reward + bonus)
    c.execute('UPDATE students SET last_daily=?, streak=? WHERE user_id=?', (today, streak, user_id))
    conn.commit()
    conn.close()
    text = t(user_id, "daily_reward", pts=reward, streak=streak)
    if bonus:
        text += t(user_id, "daily_streak", bonus=bonus)
    await message.answer(text, parse_mode="HTML")


# ════════════════════════════════════════════════════════════
# СДАЧА ДОМАШНЕГО ЗАДАНИЯ
# ════════════════════════════════════════════════════════════

@dp.message(F.text.in_(_HW_TEXTS))
async def btn_send_hw(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    print(f"[DEBUG] btn_send_hw: user_id={user_id}, text='{message.text}'")
    if is_manager(user_id) or is_lecturer(user_id):
        print(f"[DEBUG] Skipping — manager or lecturer")
        return
    student = get_student(user_id)
    print(f"[DEBUG] student found: {student is not None}")
    if not student:
        await message.answer(t(user_id, "not_registered"))
        return
    await message.answer(t(user_id, "hw_prompt"))
    await state.set_state(HWState.waiting_file)
    print(f"[DEBUG] FSM state set to waiting_file")

@dp.message(HWState.waiting_file, F.document | F.photo)
async def receive_hw_file(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    print(f"[DEBUG] receive_hw_file: user_id={user_id}")
    student = get_student(user_id)
    print(f"[DEBUG] student: {student}")
    if not student:
        print(f"[DEBUG] Student not found, clearing state")
        await state.clear()
        return

    full_name   = student["full_name"]
    lead_id     = student["lead_id"]
    eng_level   = student["level"]
    lecturer_id = student["lecturer_id"]
    folder_id = student.get("drive_folder_id", "")
    print(f"[DEBUG] folder_id='{folder_id}', GOOGLE_OK={GOOGLE_OK}, DRIVE_ROOT={DRIVE_ROOT_FOLDER_ID[:10] if DRIVE_ROOT_FOLDER_ID else 'EMPTY'}")

    # Если папки нет — создаём прямо сейчас
    if not folder_id and GOOGLE_OK and DRIVE_ROOT_FOLDER_ID:
        lect_name = LECTURERS.get(lecturer_id, {}).get("name", "Unknown")
        folder_id = create_student_folder(full_name, lead_id, lect_name, lead_id) or ""
        if folder_id:
            conn2 = sqlite3.connect('school.db')
            c2    = conn2.cursor()
            c2.execute('UPDATE students SET drive_folder_id=? WHERE user_id=?', (folder_id, user_id))
            conn2.commit()
            conn2.close()
            print(f"[DEBUG] Created missing folder: {folder_id}")

    # Определяем файл
    if message.document:
        file_obj  = message.document
        file_name = file_obj.file_name or f"hw_{lead_id}.file"
        mime_type = file_obj.mime_type or "application/octet-stream"
    else:
        file_obj  = message.photo[-1]
        file_name = f"hw_{lead_id}_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.jpg"
        mime_type = "image/jpeg"

    # Скачиваем файл из Telegram для загрузки на Drive
    tg_file    = await bot.get_file(file_obj.file_id)
    file_bytes = await bot.download_file(tg_file.file_path)
    file_data  = file_bytes.read()

    # Загружаем на Google Drive
    drive_url = ""
    if folder_id:
        drive_url = upload_homework_to_drive(file_data, file_name, folder_id, mime_type) or ""
        print(f"[DEBUG] Drive upload: {'✅ ' + drive_url[:40] if drive_url else '❌ FAILED'}")

    # Записываем в БД
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('''INSERT INTO homeworks
        (student_id, full_name, lecturer_id, level, file_id, file_name, drive_url, status, timestamp)
        VALUES (?,?,?,?,?,?,?,"pending",?)''',
        (user_id, full_name, lecturer_id, eng_level, file_obj.file_id, file_name, drive_url, ts))
    hw_id = c.lastrowid
    conn.commit()
    conn.close()

    # Записываем в Sheets
    lect_name = LECTURERS.get(lecturer_id, {}).get("name", "—")
    sheets_add_hw(lead_id, full_name, eng_level, lect_name, file_name, drive_url, "pending", 0)

    # Уведомляем студента
    await message.answer(t(user_id, "hw_received"), parse_mode="HTML")

    # Уведомляем лектора — фото отправляем как фото, файлы как документ
    if lecturer_id:
        reward_btn = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ +50 ⭐ Принять",  callback_data=f"hw_ok_{hw_id}_50"),
            InlineKeyboardButton(text="✅ +30 ⭐ Частично", callback_data=f"hw_ok_{hw_id}_30"),
            InlineKeyboardButton(text="❌ Вернуть",         callback_data=f"hw_back_{hw_id}"),
        ]])
        drive_text = f"\n📁 <a href='{drive_url}'>Открыть в Drive</a>" if drive_url else ""
        caption = (
            f"📝 <b>Новое ДЗ!</b>\n"
            f"👤 {full_name}  {lead_id}\n"
            f"🎯 Уровень: <b>{eng_level}</b>{drive_text}"
        )
        try:
            if message.photo:
                # Отправляем как фото — лектор увидит изображение
                await bot.send_photo(
                    lecturer_id,
                    file_obj.file_id,
                    caption=caption,
                    reply_markup=reward_btn,
                    parse_mode="HTML"
                )
            else:
                # Отправляем как документ
                await bot.send_document(
                    lecturer_id,
                    file_obj.file_id,
                    caption=caption,
                    reply_markup=reward_btn,
                    parse_mode="HTML"
                )
        except Exception as e:
            print(f"Notify lecturer error: {e}")

    await state.clear()


@dp.callback_query(F.data.startswith("hw_ok_"))
async def cb_hw_accept(callback: types.CallbackQuery):
    """Лектор принимает ДЗ и начисляет баллы"""
    parts   = callback.data.split("_")
    hw_id   = int(parts[2])
    reward  = int(parts[3])

    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('SELECT student_id, full_name, level, drive_url FROM homeworks WHERE id=?', (hw_id,))
    hw = c.fetchone()
    if not hw:
        conn.close()
        await callback.answer("ДЗ не найдено", show_alert=True)
        return
    student_id, full_name, level, drive_url = hw
    c.execute('UPDATE homeworks SET status="accepted", reward=? WHERE id=?', (reward, hw_id))
    conn.commit()
    conn.close()

    update_balance(student_id, reward)
    new_bal = get_balance(student_id)
    sheets_update_balance(student_id, new_bal)

    await callback.message.edit_caption(
        caption=f"✅ ДЗ принято! +{reward} ⭐ → {full_name}",
        parse_mode="HTML"
    )
    try:
        await bot.send_message(
            student_id,
            f"🎉 Лектор проверил ДЗ!\n+{reward} ⭐ на твой счёт!\n💰 Баланс: <b>{new_bal} ⭐</b>",
            parse_mode="HTML"
        )
    except Exception:
        pass
    await callback.answer("✅ Баллы начислены!")


@dp.callback_query(F.data.startswith("hw_back_"))
async def cb_hw_return(callback: types.CallbackQuery):
    """Лектор возвращает ДЗ на доработку"""
    hw_id = int(callback.data.replace("hw_back_", ""))
    conn  = sqlite3.connect('school.db')
    c     = conn.cursor()
    c.execute('SELECT student_id, full_name FROM homeworks WHERE id=?', (hw_id,))
    hw = c.fetchone()
    if not hw:
        conn.close()
        return
    student_id, full_name = hw
    c.execute('UPDATE homeworks SET status="returned" WHERE id=?', (hw_id,))
    conn.commit()
    conn.close()
    await callback.message.edit_caption(caption=f"↩️ ДЗ возвращено → {full_name}")
    try:
        lang = get_lang(student_id)
        await bot.send_message(
            student_id,
            "↩️ Лектор вернул ДЗ на доработку. Исправь и отправь снова 📝"
        )
    except Exception:
        pass
    await callback.answer("ДЗ возвращено")


# ════════════════════════════════════════════════════════════
# ЛЕКТОР
# ════════════════════════════════════════════════════════════

@dp.message(F.text == "👥 Мои студенты")
async def lect_my_students(message: types.Message):
    if not is_lecturer(message.from_user.id):
        return
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('SELECT full_name, lead_id, level, balance FROM students WHERE lecturer_id=? ORDER BY level, full_name',
              (message.from_user.id,))
    students = c.fetchall()
    conn.close()
    if not students:
        await message.answer("👥 У тебя пока нет студентов.")
        return
    text = f"👥 <b>Мои студенты ({len(students)})</b>\n\n"
    for name, lead, level, bal in students:
        text += f"{lead} · <b>{name}</b> · {level} · {bal} ⭐\n"
    await message.answer(text, parse_mode="HTML")

@dp.message(F.text == "📋 Ожидают проверки")
async def lect_pending_hw(message: types.Message):
    if not is_lecturer(message.from_user.id):
        return
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('''SELECT h.id, h.full_name, h.level, h.file_name, h.file_id, h.timestamp
                 FROM homeworks h WHERE h.lecturer_id=? AND h.status="pending"
                 ORDER BY h.timestamp''',
              (message.from_user.id,))
    pending = c.fetchall()
    conn.close()
    if not pending:
        await message.answer("✅ Нет ДЗ на проверке!")
        return
    await message.answer(f"📋 <b>Ожидают проверки: {len(pending)}</b>", parse_mode="HTML")
    for hw_id, name, level, fname, file_id, ts in pending:
        reward_btn = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ +50 ⭐",  callback_data=f"hw_ok_{hw_id}_50"),
            InlineKeyboardButton(text="✅ +30 ⭐",  callback_data=f"hw_ok_{hw_id}_30"),
            InlineKeyboardButton(text="❌ Вернуть", callback_data=f"hw_back_{hw_id}"),
        ]])
        caption = f"👤 <b>{name}</b> · {level}\n📅 {ts}\n📎 {fname}"
        # Определяем тип по расширению файла
        is_image = fname.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.webp'))
        try:
            if is_image:
                await bot.send_photo(
                    message.from_user.id, file_id,
                    caption=caption, reply_markup=reward_btn, parse_mode="HTML"
                )
            else:
                await bot.send_document(
                    message.from_user.id, file_id,
                    caption=caption, reply_markup=reward_btn, parse_mode="HTML"
                )
        except Exception as e:
            # Если не получилось — отправляем как документ
            try:
                await bot.send_document(
                    message.from_user.id, file_id,
                    caption=caption, reply_markup=reward_btn, parse_mode="HTML"
                )
            except Exception as e2:
                print(f"Send HW error: {e2}")

@dp.message(F.text == "📊 Статистика группы")
async def lect_stats(message: types.Message):
    if not is_lecturer(message.from_user.id):
        return
    lid  = message.from_user.id
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('SELECT COUNT(*), AVG(balance), MAX(balance) FROM students WHERE lecturer_id=?', (lid,))
    row = c.fetchone()
    c.execute('SELECT COUNT(*) FROM homeworks WHERE lecturer_id=? AND status="accepted"', (lid,))
    hw_done = c.fetchone()[0]
    c.execute('SELECT COUNT(*) FROM homeworks WHERE lecturer_id=? AND status="pending"', (lid,))
    hw_wait = c.fetchone()[0]
    conn.close()
    total, avg_bal, max_bal = row
    await message.answer(
        f"📊 <b>Статистика группы</b>\n\n"
        f"👥 Студентов: <b>{total}</b>\n"
        f"💰 Средний баланс: <b>{int(avg_bal or 0)} ⭐</b>\n"
        f"🏆 Максимум: <b>{max_bal or 0} ⭐</b>\n"
        f"✅ ДЗ принято: <b>{hw_done}</b>\n"
        f"⏳ На проверке: <b>{hw_wait}</b>",
        parse_mode="HTML"
    )


# ════════════════════════════════════════════════════════════
# МЕНЕДЖЕР — добавление студента
# ════════════════════════════════════════════════════════════

@dp.message(F.text == "➕ Добавить студента")
async def mgr_add_student_start(message: types.Message, state: FSMContext):
    if not is_manager(message.from_user.id):
        return
    await message.answer("👤 Введи полное имя студента (ФИО):")
    await state.set_state(AddStudentState.waiting_fullname)

@dp.message(AddStudentState.waiting_fullname)
async def mgr_got_fullname(message: types.Message, state: FSMContext):
    # Если нажата кнопка меню — отменяем FSM и обрабатываем кнопку
    menu_buttons = [
        "➕ Добавить студента", "📊 Общая статистика",
        "👥 Все студенты", "📤 Экспорт в Sheets",
        "👥 Мои студенты", "📋 Ожидают проверки", "📊 Статистика группы"
    ]
    if message.text in menu_buttons:
        await state.clear()
        await message.answer("❌ Добавление отменено. Выбери действие из меню.")
        return

    full_name = message.text.strip()
    if len(full_name) < 2:
        await message.answer("⚠️ Введи настоящее имя студента (минимум 2 символа):")
        return

    await state.update_data(full_name=full_name)
    await message.answer(
        "📱 Введи <b>Telegram username</b> студента (например @roman_66)\n"
        "или номер телефона (например +420 609 999 999):\n\n"
        "<i>Это нужно чтобы привязать студента когда он напишет боту</i>",
        parse_mode="HTML"
    )
    await state.set_state(AddStudentState.waiting_username)


@dp.message(AddStudentState.waiting_username)
async def mgr_got_username(message: types.Message, state: FSMContext):
    menu_buttons = [
        "➕ Добавить студента", "📊 Общая статистика",
        "👥 Все студенты", "📤 Экспорт в Sheets",
    ]
    if message.text in menu_buttons:
        await state.clear()
        await message.answer("❌ Добавление отменено.")
        return

    # Нормализуем контакт
    contact = message.text.strip().lstrip("@").lower()

    # ── Проверяем дубликат ──────────────────────────────────
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('''SELECT lead_id, full_name, level, lecturer_id
                 FROM students
                 WHERE lower(tg_contact) = ?''', (contact,))
    existing = c.fetchone()
    conn.close()

    if existing:
        ex_lead, ex_name, ex_level, ex_lect_id = existing
        ex_lect = LECTURERS.get(ex_lect_id, {}).get("name", "—")

        # Сохраняем контакт и данные существующего студента для дальнейших действий
        await state.update_data(
            tg_contact=contact,
            dup_lead_id=ex_lead,
            dup_level=ex_level,
            dup_lect_id=ex_lect_id
        )

        # Строим кнопки вариантов
        builder = InlineKeyboardBuilder()
        builder.button(text=f"⬆️ Повысить уровень ({ex_level} → следующий)",
                       callback_data="dup_upgrade")
        builder.button(text="👨‍🏫 Перевести к другому лектору",
                       callback_data="dup_change_lect")
        builder.button(text="✏️ Ввести другой контакт",
                       callback_data="dup_new_contact")
        builder.button(text="➕ Всё равно добавить как нового",
                       callback_data="dup_add_anyway")
        builder.adjust(1)

        await message.answer(
            f"⚠️ <b>Контакт уже в базе!</b>\n\n"
            f"👤 {ex_name}  {ex_lead}\n"
            f"🎯 Уровень: <b>{ex_level}</b>\n"
            f"👨‍🏫 Лектор: <b>{ex_lect}</b>\n\n"
            f"Что хочешь сделать?",
            reply_markup=builder.as_markup(),
            parse_mode="HTML"
        )
        return
    # ────────────────────────────────────────────────────────

    await state.update_data(tg_contact=contact)
    await message.answer("🎯 Выбери уровень:", reply_markup=levels_keyboard())
    await state.set_state(AddStudentState.waiting_level)


# ── Обработчики дубликата ─────────────────────────────────────

@dp.callback_query(F.data == "dup_upgrade")
async def dup_upgrade(callback: types.CallbackQuery, state: FSMContext):
    """Повышаем уровень существующего студента"""
    data     = await state.get_data()
    lead_id  = data.get("dup_lead_id")
    cur_level = data.get("dup_level")

    # Следующий уровень
    idx = LEVELS.index(cur_level) if cur_level in LEVELS else -1
    if idx == -1 or idx >= len(LEVELS) - 1:
        await callback.answer(f"⚠️ {cur_level} — уже максимальный уровень!", show_alert=True)
        return

    next_level = LEVELS[idx + 1]

    # Обновляем уровень в БД
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('UPDATE students SET level=? WHERE lead_id=?', (next_level, lead_id))
    c.execute('SELECT full_name FROM students WHERE lead_id=?', (lead_id,))
    name = c.fetchone()[0]
    conn.commit()
    conn.close()

    await state.clear()
    await callback.message.edit_text(
        f"✅ <b>Уровень повышен!</b>\n\n"
        f"👤 {name}  {lead_id}\n"
        f"🎯 {cur_level} → <b>{next_level}</b>\n\n"
        f"<i>Не забудь обновить папку на Drive вручную если нужно</i>",
        parse_mode="HTML"
    )

    # Уведомляем студента если он привязан
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('SELECT user_id FROM students WHERE lead_id=?', (lead_id,))
    row = c.fetchone()
    conn.close()
    if row and row[0] < 1700000000:
        try:
            await bot.send_message(
                row[0],
                f"🎉 <b>Поздравляем!</b>\n"
                f"Твой уровень повышен: {cur_level} → <b>{next_level}</b> 🏆",
                parse_mode="HTML"
            )
        except Exception:
            pass


@dp.callback_query(F.data == "dup_change_lect")
async def dup_change_lect(callback: types.CallbackQuery, state: FSMContext):
    """Переводим к другому лектору"""
    await callback.message.edit_text(
        "👨‍🏫 <b>Выбери нового лектора:</b>",
        reply_markup=lecturers_keyboard(),
        parse_mode="HTML"
    )
    await state.set_state(AddStudentState.waiting_lecturer)
    # Помечаем что это перевод, а не новый студент
    data = await state.get_data()
    await state.update_data(**data, is_transfer=True)


@dp.callback_query(F.data == "dup_new_contact")
async def dup_new_contact(callback: types.CallbackQuery, state: FSMContext):
    """Вводим другой контакт"""
    await callback.message.edit_text(
        "📱 Введи другой username или номер телефона:"
    )
    await state.set_state(AddStudentState.waiting_username)


@dp.callback_query(F.data == "dup_add_anyway")
async def dup_add_anyway(callback: types.CallbackQuery, state: FSMContext):
    """Всё равно продолжаем добавление"""
    await callback.message.edit_text("🎯 Выбери уровень:", reply_markup=levels_keyboard())
    await state.set_state(AddStudentState.waiting_level)
    await callback.answer()

@dp.callback_query(F.data.startswith("set_level_"), AddStudentState.waiting_level)
async def mgr_got_level(callback: types.CallbackQuery, state: FSMContext):
    level = callback.data.replace("set_level_", "")
    await state.update_data(level=level)
    await callback.message.edit_text("👨‍🏫 Выбери лектора:", reply_markup=lecturers_keyboard())
    await state.set_state(AddStudentState.waiting_lecturer)

@dp.callback_query(F.data.startswith("set_lect_"), AddStudentState.waiting_lecturer)
async def mgr_got_lecturer(callback: types.CallbackQuery, state: FSMContext):
    lect_id = int(callback.data.replace("set_lect_", ""))
    data    = await state.get_data()

    # Если это перевод существующего студента к новому лектору
    if data.get("is_transfer"):
        lead_id   = data.get("dup_lead_id")
        lect_name = LECTURERS.get(lect_id, {}).get("name", "—")

        conn = sqlite3.connect('school.db')
        c    = conn.cursor()
        c.execute('SELECT full_name, lecturer_id FROM students WHERE lead_id=?', (lead_id,))
        row = c.fetchone()
        old_lect = LECTURERS.get(row[1], {}).get("name", "—") if row else "—"
        name     = row[0] if row else "—"
        c.execute('UPDATE students SET lecturer_id=? WHERE lead_id=?', (lect_id, lead_id))
        conn.commit()
        conn.close()

        await state.clear()
        await callback.message.edit_text(
            f"✅ <b>Студент переведён!</b>\n\n"
            f"👤 {name}  {lead_id}\n"
            f"👨‍🏫 {old_lect} → <b>{lect_name}</b>",
            parse_mode="HTML"
        )
        return

    await state.update_data(lecturer_id=lect_id)
    await callback.message.edit_text("🌐 Выбери язык студента:", reply_markup=reg_lang_keyboard())
    await state.set_state(AddStudentState.waiting_lang)

@dp.callback_query(F.data.startswith("set_lang_"), AddStudentState.waiting_lang)
async def mgr_got_lang(callback: types.CallbackQuery, state: FSMContext):
    lang = callback.data.replace("set_lang_", "")
    data = await state.get_data()
    await state.clear()

    full_name   = data["full_name"]
    tg_contact  = data.get("tg_contact", "")
    level       = data["level"]
    lecturer_id = data["lecturer_id"]
    lect_name   = LECTURERS[lecturer_id]["name"]
    lead_id     = next_lead_id()

    # Создаём папку на Google Drive
    folder_id = create_student_folder(full_name, level, lect_name, lead_id) or ""

    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    temp_id = int(datetime.datetime.now().timestamp())
    c.execute('''INSERT OR IGNORE INTO students
        (user_id, full_name, lead_id, lang, level, lecturer_id, drive_folder_id, tg_contact)
        VALUES (?,?,?,?,?,?,?,?)''',
        (temp_id, full_name, lead_id, lang, level, lecturer_id, folder_id, tg_contact))
    conn.commit()
    conn.close()

    drive_link = f"https://drive.google.com/drive/folders/{folder_id}" if folder_id else ""
    sheets_add_student(lead_id, full_name, lang, level, lect_name, drive_link)

    # Генерируем персональную ссылку для студента
    # lead_id = "#001" → deep link = "lead_001"
    lead_param = lead_id.replace("#", "")
    bot_info   = await bot.get_me()
    invite_link = f"https://t.me/{bot_info.username}?start=lead_{lead_param}"

    contact_display = f"@{tg_contact}" if tg_contact else "не указан"
    await callback.message.edit_text(
        f"✅ <b>Студент добавлен!</b>\n\n"
        f"👤 {full_name}\n"
        f"📱 Контакт: <b>{contact_display}</b>\n"
        f"🆔 Лид: <b>{lead_id}</b>\n"
        f"🎯 Уровень: <b>{level}</b>\n"
        f"👨‍🏫 Лектор: <b>{lect_name}</b>\n"
        f"🌐 Язык: <b>{lang.upper()}</b>\n"
        f"📁 Drive: {'✅ создана' if folder_id else '⚠️ не создана'}\n\n"
        f"🔗 <b>Персональная ссылка для студента:</b>\n"
        f"<code>{invite_link}</code>\n\n"
        f"<i>Отправь эту ссылку студенту — он кликнет и сразу войдёт в систему</i>",
        parse_mode="HTML"
    )

def export_all_to_sheets():
    """Полный экспорт всех студентов в Google Sheets"""
    if not GOOGLE_OK:
        return False
    try:
        conn = sqlite3.connect('school.db')
        c    = conn.cursor()
        c.execute('SELECT user_id, full_name, lead_id, lang, level, lecturer_id, balance, streak, created_at FROM students ORDER BY level, balance DESC')
        rows = c.fetchall()
        conn.close()
        ws_students.clear()
        ws_students.append_row(['Лид #', 'ФИО', 'Язык', 'Уровень', 'Лектор', 'Баланс ⭐', 'Streak', 'Дата'])
        for r in rows:
            lect = LECTURERS.get(r[5], {}).get("name", "—")
            ws_students.append_row([r[2], r[1], r[3].upper(), r[4], lect, r[6], r[7], r[8]])
        return True
    except Exception as e:
        print(f"Export error: {e}")
        return False


@dp.message(F.text == "📊 Общая статистика")
async def mgr_stats(message: types.Message):
    if not is_manager(message.from_user.id):
        return
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('SELECT COUNT(*) FROM students')
    total = c.fetchone()[0]
    c.execute('SELECT level, COUNT(*) FROM students GROUP BY level ORDER BY level')
    by_level = c.fetchall()
    c.execute('SELECT COUNT(*) FROM homeworks WHERE status="accepted"')
    hw_done = c.fetchone()[0]
    c.execute('SELECT COUNT(*) FROM homeworks WHERE status="pending"')
    hw_wait = c.fetchone()[0]
    conn.close()

    level_text = "\n".join([f"  {lvl}: <b>{cnt}</b> студентов" for lvl, cnt in by_level]) or "  Пока нет"
    await message.answer(
        f"📊 <b>Simple Languages School</b>\n\n"
        f"👥 Всего студентов: <b>{total}</b>\n"
        f"🎯 По уровням:\n{level_text}\n\n"
        f"✅ ДЗ принято: <b>{hw_done}</b>\n"
        f"⏳ На проверке: <b>{hw_wait}</b>",
        parse_mode="HTML"
    )


@dp.message(F.text == "📤 Экспорт в Sheets")
async def mgr_export(message: types.Message):
    if not is_manager(message.from_user.id):
        return
    await message.answer("⏳ Экспортирую данные в Google Sheets...")
    ok = export_all_to_sheets()
    if ok:
        conn = sqlite3.connect('school.db')
        c    = conn.cursor()
        c.execute('SELECT COUNT(*) FROM students')
        count = c.fetchone()[0]
        conn.close()
        sheet_link = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}" if SHEET_ID else ""
        await message.answer(
            f"✅ <b>Экспорт завершён!</b>\n"
            f"📊 Студентов: <b>{count}</b>\n\n"
            f"📋 <a href='{sheet_link}'>Открыть таблицу Google Sheets</a>",
            parse_mode="HTML",
            disable_web_page_preview=True
        )
    else:
        await message.answer("❌ Ошибка. Проверь подключение к Google Sheets.")


@dp.message(F.text == "👥 Все студенты")
async def mgr_all_students(message: types.Message):
    if not is_manager(message.from_user.id):
        return
    # Показываем фильтр по уровню
    builder = InlineKeyboardBuilder()
    builder.button(text="📋 Все уровни", callback_data="filter_level_ALL")
    for lvl in LEVELS:
        builder.button(text=lvl, callback_data=f"filter_level_{lvl}")
    builder.adjust(5)
    await message.answer(
        "🎯 <b>Выбери уровень для фильтра:</b>",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )


@dp.callback_query(F.data.startswith("filter_level_"))
async def cb_filter_level(callback: types.CallbackQuery):
    if not is_manager(callback.from_user.id):
        return
    level = callback.data.replace("filter_level_", "")

    # Показываем фильтр по лектору
    builder = InlineKeyboardBuilder()
    builder.button(text="👨‍🏫 Все лекторы", callback_data=f"filter_lect_{level}_ALL")
    for lid, info in LECTURERS.items():
        builder.button(
            text=info["name"],
            callback_data=f"filter_lect_{level}_{lid}"
        )
    builder.adjust(3)
    level_label = level if level != "ALL" else "все уровни"
    await callback.message.edit_text(
        f"🎯 Уровень: <b>{level_label}</b>\n👨‍🏫 <b>Выбери лектора:</b>",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )


@dp.callback_query(F.data.startswith("filter_lect_"))
async def cb_filter_lect(callback: types.CallbackQuery):
    if not is_manager(callback.from_user.id):
        return
    # callback_data = "filter_lect_A1_8399513588" или "filter_lect_ALL_ALL"
    parts      = callback.data.replace("filter_lect_", "").split("_")
    level      = parts[0]
    lect_str   = parts[1]

    conn = sqlite3.connect('school.db')
    c    = conn.cursor()

    if level == "ALL" and lect_str == "ALL":
        c.execute('SELECT lead_id, full_name, level, balance, lecturer_id FROM students ORDER BY level, balance DESC')
    elif level == "ALL":
        c.execute('SELECT lead_id, full_name, level, balance, lecturer_id FROM students WHERE lecturer_id=? ORDER BY level, balance DESC',
                  (int(lect_str),))
    elif lect_str == "ALL":
        c.execute('SELECT lead_id, full_name, level, balance, lecturer_id FROM students WHERE level=? ORDER BY balance DESC',
                  (level,))
    else:
        c.execute('SELECT lead_id, full_name, level, balance, lecturer_id FROM students WHERE level=? AND lecturer_id=? ORDER BY balance DESC',
                  (level, int(lect_str)))

    rows = c.fetchall()
    # Также берём tg_contact для отображения
    conn2 = sqlite3.connect('school.db')
    c2    = conn2.cursor()

    level_label = level if level != "ALL" else "все уровни"
    lect_label  = LECTURERS.get(int(lect_str), {}).get("name", "все лекторы") if lect_str != "ALL" else "все лекторы"

    if not rows:
        await callback.message.edit_text(
            f"👥 Уровень: {level_label} · {lect_label}\n\n<i>Студентов не найдено</i>",
            parse_mode="HTML"
        )
        conn2.close()
        return

    text = f"👥 <b>Студенты ({len(rows)})</b>  {level_label} · {lect_label}\n\n"
    builder = InlineKeyboardBuilder()
    for lead, name, lvl, bal, lect_id in rows:
        # Берём контакт
        c2.execute('SELECT tg_contact, user_id FROM students WHERE lead_id=?', (lead,))
        row2 = c2.fetchone()
        contact   = row2[0] if row2 else ""
        linked    = "✅" if row2 and row2[1] < 1700000000 else "⏳"
        contact_s = f"@{contact}" if contact else "нет контакта"
        text += f"{lead} · <b>{name}</b> · {lvl} · {bal}⭐ · {linked} {contact_s}\n"
        builder.button(text=f"✏️ {lead} {name}", callback_data=f"edit_student_{lead}")

    conn2.close()
    builder.adjust(1)

    text += "\n✅ — привязан  ⏳ — ещё не написал боту"
    if len(text) > 4000:
        text = text[:4000] + "\n..."
    await callback.message.edit_text(
        text,
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )


# ── Редактирование студента ──────────────────────────────────

@dp.callback_query(F.data.startswith("edit_student_"))
async def cb_edit_student(callback: types.CallbackQuery, state: FSMContext):
    if not is_manager(callback.from_user.id):
        return
    lead_id = callback.data.replace("edit_student_", "")
    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('SELECT full_name, tg_contact, level, lecturer_id FROM students WHERE lead_id=?', (lead_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        await callback.answer("Студент не найден", show_alert=True)
        return

    name, contact, level, lect_id = row
    lect = LECTURERS.get(lect_id, {}).get("name", "—")
    contact_s = f"@{contact}" if contact else "не указан"

    await state.update_data(edit_lead_id=lead_id)
    await state.set_state(EditStudentState.waiting_new_contact)

    builder = InlineKeyboardBuilder()
    builder.button(text="❌ Отмена", callback_data="edit_cancel")

    await callback.message.answer(
        f"✏️ <b>Редактирование студента</b>\n\n"
        f"👤 {name}  {lead_id}\n"
        f"🎯 {level} · {lect}\n"
        f"📱 Текущий контакт: <b>{contact_s}</b>\n\n"
        f"Введи новый username (@username) или номер телефона:",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()

@dp.callback_query(F.data == "edit_cancel")
async def cb_edit_cancel(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Редактирование отменено.")

@dp.message(EditStudentState.waiting_new_contact)
async def edit_got_contact(message: types.Message, state: FSMContext):
    data     = await state.get_data()
    lead_id  = data.get("edit_lead_id")
    contact  = message.text.strip().lstrip("@").lower()
    await state.clear()

    conn = sqlite3.connect('school.db')
    c    = conn.cursor()
    c.execute('UPDATE students SET tg_contact=? WHERE lead_id=?', (contact, lead_id))
    # Сбрасываем user_id на временный — студент должен написать /start заново
    temp_id = int(datetime.datetime.now().timestamp())
    c.execute('UPDATE students SET user_id=? WHERE lead_id=?', (temp_id, lead_id))
    conn.commit()
    c.execute('SELECT full_name FROM students WHERE lead_id=?', (lead_id,))
    name = c.fetchone()[0]
    conn.close()

    await message.answer(
        f"✅ <b>Контакт обновлён!</b>\n\n"
        f"👤 {name}  {lead_id}\n"
        f"📱 Новый контакт: <b>@{contact}</b>\n\n"
        f"Попроси студента написать /start боту для привязки.",
        parse_mode="HTML"
    )




# ════════════════════════════════════════════════════════════
# ЗАПУСК
# ════════════════════════════════════════════════════════════

async def main():
    init_db()
    print("🤖 Simple Languages School Bot запущен!")
    print(f"   Google API: {'✅' if GOOGLE_OK else '⚠️ недоступен'}")
    print(f"   Лекторов: {len(LECTURERS)}")
    print(f"   Уровни: {', '.join(LEVELS)}")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())