# authorize_drive.py
# Запусти этот скрипт ОДИН РАЗ чтобы авторизоваться в Google Drive
# После этого бот будет загружать файлы от твоего имени

from google_auth_oauthlib.flow import InstalledAppFlow
import pickle
import os

SCOPES = [
    'https://www.googleapis.com/auth/drive',
    'https://www.googleapis.com/auth/spreadsheets',
]

OAUTH_FILE = 'config/oauth_credentials.json'
TOKEN_FILE  = 'config/user_token.pickle'

print("🔑 Авторизация Google Drive...")
print("Сейчас откроется браузер — войди в свой аккаунт")
print()

flow = InstalledAppFlow.from_client_secrets_file(OAUTH_FILE, SCOPES)
creds = flow.run_local_server(port=0)

# Сохраняем токен
with open(TOKEN_FILE, 'wb') as f:
    pickle.dump(creds, f)

print()
print(f"✅ Авторизация успешна!")
print(f"✅ Токен сохранён в {TOKEN_FILE}")
print()
print("Теперь запускай main.py — файлы будут загружаться в твой Drive!")
