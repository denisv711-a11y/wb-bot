import os
import io
import json
import logging
import requests
import pandas as pd
import gspread
from aiogram import Bot, Dispatcher, executor, types
from google.oauth2.service_account import Credentials

# --- Логирование ---
logging.basicConfig(level=logging.INFO)

# --- Переменные окружения ---
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
WB_API_KEY = os.getenv("WB_API_KEY")
GSHEET_ID = os.getenv("GSHEET_ID")
ALLOWED_USERS = list(map(int, os.getenv("ALLOWED_USERS", "").split(",")))

# --- Google Sheets ---
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
google_creds_json = json.loads(os.getenv("GOOGLE_CREDENTIALS"))
creds = Credentials.from_service_account_info(google_creds_json, scopes=SCOPES)
client = gspread.authorize(creds)
sheet = client.open_by_key(GSHEET_ID)

# --- Telegram ---
bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher(bot)


def check_user(user_id: int):
    return user_id in ALLOWED_USERS


# --- Обработка файла CSV/Excel ---
async def process_file(file: bytes, filename: str):
    if filename.endswith(".csv"):
        df = pd.read_csv(io.BytesIO(file))
    elif filename.endswith(".xlsx"):
        df = pd.read_excel(io.BytesIO(file))
    else:
        return None
    df = df.drop_duplicates()
    df = df.fillna("")
    return df


# --- Загрузка в Google Sheets ---
def upload_to_sheets(df, worksheet_name="Загрузки"):
    try:
        ws = sheet.worksheet(worksheet_name)
    except gspread.exceptions.WorksheetNotFound:
        ws = sheet.add_worksheet(title=worksheet_name, rows="1000", cols="20")
    ws.clear()
    ws.update([df.columns.values.tolist()] + df.values.tolist())


# --- Wildberries API ---
def get_wb_sales():
    url = "https://statistics-api.wildberries.ru/api/v1/supplier/sales"
    headers = {"Authorization": WB_API_KEY}
    r = requests.get(url, headers=headers)
    data = r.json()
    df = pd.DataFrame(data)
    return df


# --- Команды Telegram ---
@dp.message_handler(commands=["start", "help"])
async def send_welcome(message: types.Message):
    await message.answer("👋 Привет! Я бот для загрузки данных в Google Sheets.\n\n"
                         "📌 Команды:\n"
                         "/upload – загрузить файл\n"
                         "/report – подтянуть данные с WB API")


@dp.message_handler(commands=["report"])
async def get_report(message: types.Message):
    if not check_user(message.from_user.id):
        return await message.answer("⛔ Нет доступа")
    df = get_wb_sales()
    upload_to_sheets(df, worksheet_name="Продажи")
    await message.answer(f"✅ Данные с WB API загружены ({len(df)} строк).")


@dp.message_handler(content_types=types.ContentType.DOCUMENT)
async def handle_docs(message: types.Message):
    if not check_user(message.from_user.id):
        return await message.answer("⛔ Нет доступа")
    file_id = message.document.file_id
    file = await bot.get_file(file_id)
    file_data = await bot.download_file(file.file_path)
    df = await process_file(file_data.read(), message.document.file_name)
    if df is None:
        return await message.answer("❌ Неподдерживаемый формат файла")
    upload_to_sheets(df, worksheet_name="Загрузки")
    await message.answer(f"✅ Файл загружен ({len(df)} строк).")


if __name__ == "__main__":
    executor.start_polling(dp, skip_updates=True)
