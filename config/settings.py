import os
from dotenv import load_dotenv
load_dotenv()

TELEGRAM_TOKEN          = os.getenv("TELEGRAM_TOKEN")
ADMIN_ID                = int(os.getenv("ADMIN_ID", 0))
SHEET_ID                = os.getenv("SHEET_ID", "")
DRIVE_ROOT_FOLDER_ID    = os.getenv("DRIVE_ROOT_FOLDER_ID", "")
GOOGLE_CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE", "config/credentials.json")
MANAGER_EMAIL           = os.getenv("MANAGER_EMAIL", "")  # твой Google email

if not TELEGRAM_TOKEN:
    raise ValueError("❌ TELEGRAM_TOKEN не найден в .env")