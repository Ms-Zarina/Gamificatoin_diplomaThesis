# =============================================================
# 🎨 КОНФИГ — Simple Languages School
# =============================================================

# --- Роли ---
MANAGER_ID = 879801629 # Зарина — главный менеджер

LECTURERS = {
    8399513588: {
        "name":     "Simple čeština",
        "subject":  "Čeština",
        "username": "",
    },
    429085777: {
        "name":     "Антон",
        "subject":  "Čeština",
        "username": "",
    },
}

# --- Уровни ---
LEVELS = ["A1", "A2", "B1", "B2"]

# --- Языки школы (для папок Google Drive) ---
SCHOOL_SUBJECT = "Čeština"   # название языка для папок

# --- Брend ---
BRAND = {
    "school_name":  "Simple Languages School",
    "coin_emoji":   "⭐",
    "coin_name":    {"ru": "баллов",  "ua": "балів",   "en": "points"},
    "daily_reward":       50,
    "daily_streak_bonus": 100,

    "levels": [
        {"name": "🌱 Začátečník / Новичок", "min": 0},
        {"name": "📚 Mírně pokročilý",      "min": 300},
        {"name": "⚡ Pokročilý",             "min": 800},
        {"name": "🏆 Expert",               "min": 1500},
    ],
}

# --- Магазин ---
SHOP_ITEMS = [
    {"id": "item_1", "name": {"ru": "🎫 Скидка 10% на урок",      "ua": "🎫 Знижка 10% на урок",   "en": "🎫 10% lesson discount"},  "price": 200},
    {"id": "item_2", "name": {"ru": "📚 Бонусный материал",       "ua": "📚 Бонусний матеріал",     "en": "📚 Bonus materials"},       "price": 500},
    {"id": "item_3", "name": {"ru": "🎥 Разбор ошибок (30 мин)",  "ua": "🎥 Розбір помилок (30 хв)","en": "🎥 Error review (30 min)"}, "price": 900},
    {"id": "item_4", "name": {"ru": "💎 VIP-урок 1 час",          "ua": "💎 VIP-урок 1 година",     "en": "💎 VIP lesson 1 hour"},     "price": 1500},
]

# --- Задания ---
TASKS = {
    "homework":   {"reward": 50,  "name": {"ru": "Домашнее задание", "ua": "Домашнє завдання", "en": "Homework"}},
    "quiz":       {"reward": 30,  "name": {"ru": "Тест",             "ua": "Тест",             "en": "Quiz"}},
    "attendance": {"reward": 20,  "name": {"ru": "Присутствие",      "ua": "Присутність",      "en": "Attendance"}},
    "module":     {"reward": 150, "name": {"ru": "Модуль завершён",  "ua": "Модуль завершено", "en": "Module done"}},
}

# --- Тексты интерфейса (3 языка) ---
TEXTS = {
    "ru": {
        "choose_lang":   "👋 Добро пожаловать!\nВыбери язык / Choose language:",
        "welcome":       "🎓 Добро пожаловать в <b>Simple Languages School</b>!\n\nЗарабатывай ⭐ баллы за задания и обменивай на призы 🎁",
        "balance":       "💰 Баланс",
        "shop":          "🛒 Магазин",
        "ranking":       "🏆 Рейтинг",
        "my_stats":      "📊 Статистика",
        "send_hw":       "📤 Сдать ДЗ",
        "balance_msg":   "💰 Твой баланс: <b>{bal} ⭐</b>\n{level}\n🏆 Место: <b>#{rank}</b>",
        "hw_prompt":     "📎 Отправь файл с домашним заданием:",
        "hw_received":   "✅ ДЗ получено! Лектор проверит и начислит баллы.",
        "hw_rewarded":   "🎉 Лектор проверил ДЗ!\n+{pts} ⭐ на твой счёт!\n💰 Баланс: <b>{bal} ⭐</b>",
        "not_registered":"⚠️ Ты ещё не зарегистрирован. Обратись к менеджеру.",
        "shop_title":    "🛒 <b>Магазин призов</b>\n💰 Баланс: <b>{bal} ⭐</b>",
        "not_enough":    "⚠️ Нужно ещё {n} ⭐",
        "bought":        "✅ Куплено: {item}\n💰 Остаток: <b>{bal} ⭐</b>",
        "top_title":     "🏆 <b>ТОП Simple Languages School</b>\n\n",
        "my_place":      "\n📍 Ты: #{rank} · {level} · {bal} ⭐",
        "daily_done":    "⏰ Уже получил сегодня! Возвращайся завтра 🌅\n🔥 Streak: {streak} дней",
        "daily_reward":  "🎁 Ежедневный бонус: <b>+{pts} ⭐</b>\n🔥 Streak: <b>{streak} дней</b>",
        "daily_streak":  "\n🎉 <b>7-дневный бонус: +{bonus} ⭐!</b>",
    },
    "ua": {
        "choose_lang":   "👋 Ласкаво просимо!\nВибери мову / Choose language:",
        "welcome":       "🎓 Ласкаво просимо до <b>Simple Languages School</b>!\n\nЗаробляй ⭐ бали за завдання та обмінюй на призи 🎁",
        "balance":       "💰 Баланс",
        "shop":          "🛒 Магазин",
        "ranking":       "🏆 Рейтинг",
        "my_stats":      "📊 Статистика",
        "send_hw":       "📤 Здати ДЗ",
        "balance_msg":   "💰 Твій баланс: <b>{bal} ⭐</b>\n{level}\n🏆 Місце: <b>#{rank}</b>",
        "hw_prompt":     "📎 Надішли файл з домашнім завданням:",
        "hw_received":   "✅ ДЗ отримано! Лектор перевірить та нарахує бали.",
        "hw_rewarded":   "🎉 Лектор перевірив ДЗ!\n+{pts} ⭐ на твій рахунок!\n💰 Баланс: <b>{bal} ⭐</b>",
        "not_registered":"⚠️ Ти ще не зареєстрований. Звернись до менеджера.",
        "shop_title":    "🛒 <b>Магазин призів</b>\n💰 Баланс: <b>{bal} ⭐</b>",
        "not_enough":    "⚠️ Потрібно ще {n} ⭐",
        "bought":        "✅ Куплено: {item}\n💰 Залишок: <b>{bal} ⭐</b>",
        "top_title":     "🏆 <b>ТОП Simple Languages School</b>\n\n",
        "my_place":      "\n📍 Ти: #{rank} · {level} · {bal} ⭐",
        "daily_done":    "⏰ Вже отримав сьогодні! Повертайся завтра 🌅\n🔥 Streak: {streak} днів",
        "daily_reward":  "🎁 Щоденний бонус: <b>+{pts} ⭐</b>\n🔥 Streak: <b>{streak} днів</b>",
        "daily_streak":  "\n🎉 <b>7-денний бонус: +{bonus} ⭐!</b>",
    },
    "en": {
        "choose_lang":   "👋 Welcome!\nВыбери язык / Choose language:",
        "welcome":       "🎓 Welcome to <b>Simple Languages School</b>!\n\nEarn ⭐ points for tasks and exchange for prizes 🎁",
        "balance":       "💰 Balance",
        "shop":          "🛒 Shop",
        "ranking":       "🏆 Ranking",
        "my_stats":      "📊 Stats",
        "send_hw":       "📤 Submit HW",
        "balance_msg":   "💰 Your balance: <b>{bal} ⭐</b>\n{level}\n🏆 Place: <b>#{rank}</b>",
        "hw_prompt":     "📎 Send your homework file:",
        "hw_received":   "✅ Homework received! Lecturer will check and award points.",
        "hw_rewarded":   "🎉 Homework checked!\n+{pts} ⭐ added!\n💰 Balance: <b>{bal} ⭐</b>",
        "not_registered":"⚠️ You are not registered yet. Contact the manager.",
        "shop_title":    "🛒 <b>Prize Shop</b>\n💰 Balance: <b>{bal} ⭐</b>",
        "not_enough":    "⚠️ Need {n} more ⭐",
        "bought":        "✅ Purchased: {item}\n💰 Left: <b>{bal} ⭐</b>",
        "top_title":     "🏆 <b>TOP Simple Languages School</b>\n\n",
        "my_place":      "\n📍 You: #{rank} · {level} · {bal} ⭐",
        "daily_done":    "⏰ Already claimed today! Come back tomorrow 🌅\n🔥 Streak: {streak} days",
        "daily_reward":  "🎁 Daily bonus: <b>+{pts} ⭐</b>\n🔥 Streak: <b>{streak} days</b>",
        "daily_streak":  "\n🎉 <b>7-day bonus: +{bonus} ⭐!</b>",
    },
}