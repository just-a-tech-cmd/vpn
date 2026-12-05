import os
from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int = 0) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


BOT_TOKEN = os.getenv("BOT_TOKEN")
YOOKASSA_SHOP_ID = os.getenv("YOOKASSA_SHOP_ID")
YOOKASSA_SECRET_KEY = os.getenv("YOOKASSA_SECRET_KEY")
# Оплата: звёзды Telegram (XTR) и СБП через ЮKassa
STARS_RUB_RATE = _float("STARS_RUB_RATE", 1.5)                       # 1 ⭐ = столько рублей в твоём прайсе
YOOKASSA_FORCE_SBP = os.getenv("YOOKASSA_FORCE_SBP", "0") == "1"     # сразу открывать СБП (должен быть включён в ЮKassa)
ADMIN_ID = _int("ADMIN_ID")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "@admin")
VPN_LINK = os.getenv("VPN_LINK", "").strip()

# Ссылки для меню (можно оставить пустыми и задать из бота: /design → Ссылки)
CHANNEL_LINK = os.getenv("CHANNEL_LINK", "").strip()
INSTAGRAM_LINK = os.getenv("INSTAGRAM_LINK", "").strip()
TIKTOK_LINK = os.getenv("TIKTOK_LINK", "").strip()
YOUTUBE_LINK = os.getenv("YOUTUBE_LINK", "").strip()

# Прокси — только из .env (в коде секретов не держим)
PROXY_HOST = os.getenv("PROXY_HOST", "").strip()
PROXY_PORT = _int("PROXY_PORT")
PROXY_USER = os.getenv("PROXY_USER", "")
PROXY_PASS_TEMPLATE = os.getenv("PROXY_PASS_TEMPLATE", "")

COUNTRIES_ISO = {
    "Ботсвана": "BW", "Чили": "CL", "США": "US", "Канада": "CA",
    "Индонезия": "ID", "Великобритания": "GB", "Узбекистан": "UZ", "Таиланд": "TH"
}

PRICES = {
    "Ботсвана": _int("PRICE_BOTSWANA", 130),
    "Чили": _int("PRICE_CHILE", 60),
    "США": _int("PRICE_USA", 70),
    "Канада": _int("PRICE_CANADA", 70),
    "Индонезия": _int("PRICE_INDONESIA", 74),
    "Великобритания": _int("PRICE_UK", 94),
    "Узбекистан": _int("PRICE_UZBEKISTAN", 104),
    "Таиланд": _int("PRICE_THAILAND", 124),
}
