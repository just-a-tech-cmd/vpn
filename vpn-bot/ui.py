"""Оформление бота: эмодзи, кнопки, баннер, стикеры, ссылки.
Всё, что можно, меняется из бота командой /design (хранится в базе)."""
import html as _html
import logging
import os
import re
from datetime import datetime, timedelta, timezone

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
import database as db

# Значения по умолчанию из .env (из бота их можно переопределить через /design)
USE_PREMIUM_ENV = os.getenv("USE_PREMIUM_EMOJI", "0") == "1"
BUTTON_COLORS = os.getenv("BUTTON_COLORS", "1") == "1"
WELCOME_STICKER_ENV = os.getenv("WELCOME_STICKER", "").strip()

MSK = timezone(timedelta(hours=3))     # даты показываем по Москве


def fmt_date(ts: int) -> str:
    return datetime.fromtimestamp(ts, MSK).strftime("%d.%m.%Y")


# ── Места для эмодзи ─────────────────────────────────────────────────
# ключ: (обычный эмодзи, custom_emoji_id по умолчанию)
EMOJI = {
    "brand":      ("🌎", ""),
    "plans":      ("💳", ""),
    "trial":      ("🎁", ""),
    "keys":       ("🔑", ""),
    "privileges": ("💎", ""),
    "guide":      ("📖", ""),
    "about":      ("ℹ️", ""),
    "help":       ("❓", ""),
    "back":       ("⬅️", ""),
    "shop":       ("🛒", ""),
    "channel":    ("📢", ""),
    "socials":    ("🌐", ""),
    "instagram":  ("📸", ""),
    "tiktok":     ("🎵", ""),
    "youtube":    ("▶️", ""),
    "ios":        ("📱", ""),
    "android":    ("🤖", ""),
    "windows":    ("🖥", ""),
    "macos":      ("🍏", ""),
    "sbp":        ("🏦", ""),
    "stars":      ("⭐", ""),
    "pay":        ("💰", ""),
    "check":      ("✅", ""),
    "renew":      ("🔁", ""),
    "reissue":    ("🔄", ""),
    "history":    ("🧾", ""),
    "unlimited":  ("♾", ""),
}
SLOT_LABELS = {
    "brand": "Заголовок приветствия", "plans": "Кнопка «Тарифы»", "trial": "Кнопка «Пробный период»",
    "keys": "Кнопка «Мои ключи»", "privileges": "Кнопка «Привилегии»", "guide": "Кнопка «Инструкция»",
    "about": "Кнопка «О нас»", "help": "Кнопка «Помощь»", "back": "Кнопка «Назад»",
    "shop": "Кнопка «Магазин аккаунтов»", "channel": "Кнопка «Наш канал»", "socials": "Кнопка «Соцсети»",
    "instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube",
    "ios": "Платформа iOS", "android": "Платформа Android", "windows": "Платформа Windows",
    "macos": "Платформа macOS", "sbp": "Кнопка «СБП»", "stars": "Кнопка «Звёзды»",
    "pay": "Строка «Оплата»", "check": "Кнопка «Я оплатил»", "renew": "Кнопка «Продлить»",
    "reissue": "Кнопка «Перевыпустить»", "history": "Кнопка «История платежей»", "unlimited": "Строка «Безлимит»",
}

# ── Стикеры: куда бот их отправляет ──────────────────────────────────
STICKER_SLOTS = {
    "start": "Приветствие (/start)",
    "paid": "После успешной оплаты",
    "trial": "Пробный период выдан",
    "expired": "Подписка истекла",
}

# ── Ссылки: кнопки «Наш канал», «Соцсети», «Магазин» ─────────────────
LINK_NAMES = {
    "channel": "Наш канал", "shop": "Магазин аккаунтов",
    "instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube",
}
_LINK_DEFAULTS = {
    "channel": config.CHANNEL_LINK, "shop": config.SHOP_LINK,
    "instagram": config.INSTAGRAM_LINK, "tiktok": config.TIKTOK_LINK, "youtube": config.YOUTUBE_LINK,
}

# ── Настройки из базы (кэш) ──────────────────────────────────────────
_S: dict = {}
_WARNED: set = set()


async def load_settings():
    global _S
    _S = await db.get_settings()


async def set_setting(key: str, value: str):
    await db.set_setting(key, value)
    _S[key] = value


async def delete_setting(key: str):
    await db.delete_setting(key)
    _S.pop(key, None)


def setting(key: str):
    return _S.get(key)


def premium_on() -> bool:
    v = _S.get("premium")
    return (v == "1") if v is not None else USE_PREMIUM_ENV


def sticker(slot: str) -> str:
    v = _S.get(f"sticker:{slot}")          # "" = админ убрал стикер
    if v is None and slot == "start":
        return WELCOME_STICKER_ENV
    return v or ""


def banner() -> str:
    return _S.get("banner") or ""          # file_id фото-баннера ("" = без баннера)


def emoji_id(key: str) -> str:
    return _S.get(f"emoji:{key}") or EMOJI[key][1]


def normalize_link(raw: str, allow_at: bool = False):
    """Приводит ввод к рабочей ссылке или возвращает None."""
    raw = (raw or "").strip()
    raw = re.sub(r"^(https?):(?!//)/*", r"\1://", raw)    # https:www.x.com → https://www.x.com
    if allow_at and re.fullmatch(r"@[A-Za-z0-9_]{4,32}", raw):
        return "https://t.me/" + raw[1:]
    if re.match(r"^https?://\S+$", raw):
        return raw
    if re.match(r"^(t\.me|[\w-]+(\.[\w-]+)*\.[a-zA-Z]{2,})/\S*$", raw):    # без https:// — добавим
        return "https://" + raw
    return None


def link(name: str) -> str:
    """Ссылка из настроек бота (/design), а если не задана — из .env. Пусто = кнопки нет.
    Некорректная ссылка не роняет бота: опечатку чиним, остальное скрываем."""
    v = _S.get(f"link:{name}")
    if v is None:
        v = _LINK_DEFAULTS.get(name, "")
    if not v:
        return ""
    fixed = normalize_link(v, allow_at=(name in ("channel", "shop")))
    if not fixed:
        if name not in _WARNED:
            _WARNED.add(name)
            logging.warning("Некорректная ссылка %s: %r — кнопка скрыта. Исправь в .env или /design", name, v)
        return ""
    return fixed


# ── Помощники для текстов и кнопок ───────────────────────────────────
def e(key: str) -> str:
    """Эмодзи для HTML-текста (анимированный, если включено и ID задан)."""
    fallback = EMOJI[key][0]
    cid = emoji_id(key)
    if premium_on() and cid:
        return f'<tg-emoji emoji-id="{cid}">{fallback}</tg-emoji>'
    return fallback


def btn(text, emoji=None, *, cb=None, url=None, style=None) -> InlineKeyboardButton:
    """Кнопка. style: 'primary' (синяя) | 'success' (зелёная) | 'danger' (красная)."""
    extra = {}
    if emoji:
        fallback = EMOJI[emoji][0]
        cid = emoji_id(emoji)
        if premium_on() and cid:
            extra["icon_custom_emoji_id"] = cid
        else:
            text = f"{fallback} {text}"
    if style and BUTTON_COLORS:
        extra["style"] = style
    return InlineKeyboardButton(text=text, callback_data=cb, url=url, **extra)


def back_kb(cb: str = "back_main", text: str = "Назад") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[btn(text, "back", cb=cb)]])


async def send_sticker(bot, chat_id: int, slot: str):
    """Стикер для события (если админ его задал в /design). Ошибки не критичны."""
    fid = sticker(slot)
    if not fid:
        return
    try:
        await bot.send_sticker(chat_id, fid)
    except Exception as ex:
        logging.warning("sticker %s failed: %s", slot, ex)


# ── Экраны: баннер (фото + подпись) или обычный текст ────────────────
CAPTION_MAX = 1000   # лимит подписи к фото в Telegram — 1024 символа


def _visible_len(text: str) -> int:
    return len(_html.unescape(re.sub(r"<[^>]*>", "", text)))


async def send_screen(message: Message, text: str, kb=None):
    """Новое сообщение-экран: с баннером, если он задан и подпись влезает."""
    photo = banner()
    if photo and _visible_len(text) <= CAPTION_MAX:
        try:
            await message.answer_photo(photo, caption=text, reply_markup=kb)
            return
        except TelegramBadRequest as ex:
            logging.warning("banner send failed: %s", ex)
    await message.answer(text, reply_markup=kb)


async def _replace(msg, text: str, kb, photo: str):
    """Новое сообщение вместо старого (когда старое отредактировать нельзя)."""
    sent = False
    if photo:
        try:
            await msg.answer_photo(photo, caption=text, reply_markup=kb)
            sent = True
        except TelegramBadRequest as ex:
            logging.warning("banner send failed: %s", ex)
    if not sent:
        await msg.answer(text, reply_markup=kb)
    try:
        await msg.delete()
    except TelegramBadRequest:
        pass


# ошибки Telegram, после которых сообщение проще пересоздать, чем править
_RECREATE_ERRORS = (
    "can't be edited", "no text in the message", "no caption in the message", "message to edit not found",
)


async def edit(callback: CallbackQuery, text: str, kb=None, answer: bool = True, banner_on: bool = True):
    """Показывает экран на месте нажатой кнопки.
    С баннером все экраны — фото-сообщения с подписью (меняем caption); текст в фото не превратить,
    поэтому при смене типа сообщение пересоздаём. Сообщения, которые Telegram не даёт править
    (например, счёт на оплату звёздами), тоже пересоздаём. 'message is not modified' игнорируем."""
    msg = callback.message
    photo = banner() if banner_on else ""
    use_photo = bool(photo) and _visible_len(text) <= CAPTION_MAX
    try:
        if use_photo and msg.photo:
            await msg.edit_caption(caption=text, reply_markup=kb)
        elif not use_photo and not msg.photo:
            await msg.edit_text(text, reply_markup=kb)
        else:
            await _replace(msg, text, kb, photo if use_photo else "")
    except TelegramBadRequest as ex:
        err = str(ex)
        if "message is not modified" in err:
            pass
        elif any(x in err for x in _RECREATE_ERRORS):
            await _replace(msg, text, kb, photo if use_photo else "")
        else:
            raise
    if answer:
        await callback.answer()
