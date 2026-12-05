import os
import re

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
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.lstrip("-").isdigit()]
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "@dump1991")

MARZBAN_API_URL = os.getenv("MARZBAN_API_URL", "").rstrip("/")
MARZBAN_ADMIN_USER = os.getenv("MARZBAN_ADMIN_USER")
MARZBAN_ADMIN_PASS = os.getenv("MARZBAN_ADMIN_PASS")
MARZBAN_INBOUND = os.getenv("MARZBAN_INBOUND", "VLESS gRPC 8080")   # тег inbound в Marzban

YOOKASSA_SHOP_ID = os.getenv("YOOKASSA_SHOP_ID")
YOOKASSA_SECRET_KEY = os.getenv("YOOKASSA_SECRET_KEY")
YOOKASSA_FORCE_SBP = os.getenv("YOOKASSA_FORCE_SBP", "0") == "1"      # сразу открывать СБП (должен быть включён в ЮKassa)
STARS_RUB_RATE = _float("STARS_RUB_RATE", 1.5)                        # 1 ⭐ = столько рублей в твоём прайсе

# Канал: для проверки подписки (пробный период) и для кнопки «Наш канал»
_cid = os.getenv("CHANNEL_ID", "").strip()
CHANNEL_ID = int(_cid) if re.fullmatch(r"-?\d+", _cid) else (_cid or None)
CHANNEL_INVITE_LINK = os.getenv("CHANNEL_INVITE_LINK", "").strip()
CHANNEL_LINK = os.getenv("CHANNEL_LINK", "").strip() or CHANNEL_INVITE_LINK

# Ссылки для меню (можно оставить пустыми и задать из бота: /design → Ссылки)
SHOP_LINK = os.getenv("SHOP_LINK", "").strip()
INSTAGRAM_LINK = os.getenv("INSTAGRAM_LINK", "").strip()
TIKTOK_LINK = os.getenv("TIKTOK_LINK", "").strip()
YOUTUBE_LINK = os.getenv("YOUTUBE_LINK", "").strip()

TRIAL_DAYS = _int("TRIAL_DAYS", 3)

DB_PATH = "vpnbot.db"

PLANS = {
    "1m":  {"title": "1 месяц",    "days": 30,  "price": 139},
    "3m":  {"title": "3 месяца",   "days": 90,  "price": 393},
    "6m":  {"title": "6 месяцев",  "days": 180, "price": 744},
    "12m": {"title": "12 месяцев", "days": 365, "price": 1399},
}
