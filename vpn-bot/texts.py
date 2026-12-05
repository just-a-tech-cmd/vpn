"""Тексты бота. Стандартные ниже; админ может заменить их из бота (/design → Тексты)."""
import html
import re
import time

import config
import ui
from config import PLANS, TRIAL_DAYS
from ui import e, fmt_date

LABELS = {
    "start": "Приветствие (/start)",
    "about": "«О нас»",
    "privileges": "Привилегии",
    "instructions": "Инструкция — выбор платформы",
    "ios": "Инструкция: iOS",
    "android": "Инструкция: Android",
    "windows": "Инструкция: Windows",
    "macos": "Инструкция: macOS",
    "payments": "Способы оплаты (/currency)",
    "legal": "Юридическая информация (/legal)",
}

_TG_EMOJI = re.compile(r'<tg-emoji emoji-id="\d+">(.*?)</tg-emoji>', re.S)


def days_word(n: int) -> str:
    n = abs(n)
    if 11 <= n % 100 <= 14:
        return f"{n} дней"
    return f"{n} " + {1: "день", 2: "дня", 3: "дня", 4: "дня"}.get(n % 10, "дней")


def discount_pct(plan: dict) -> int:
    """Скидка тарифа относительно цены за месяц на тарифе «1 месяц»."""
    base = PLANS["1m"]["price"] / (PLANS["1m"]["days"] / 30)
    per_month = plan["price"] / (plan["days"] / 30)
    return max(0, round((1 - per_month / base) * 100))


def _support() -> str:
    return html.escape(config.SUPPORT_USERNAME)


# ── Стандартные тексты ───────────────────────────────────────────────
def default_start() -> str:
    return (
        f"{e('brand')} Здравствуйте, {{name}}!\n\n"
        "📸 Лента грузится медленно, любимые сайты недоступны? "
        "Включите VPN в один клик — и забудьте про долгое ожидание и блокировки.\n\n"
        "<b>SUSLIK_VPN</b> — быстрый и безопасный VPN, который стабильно работает в России 🇷🇺\n\n"
        "<blockquote>"
        f"{e('unlimited')} Безлимитный трафик\n"
        "📱 iOS, Android, Windows и macOS\n"
        "🔑 Подходит для любого VPN-клиента\n"
        f"{e('pay')} Оплата через СБП и Telegram Stars ⭐\n"
        f"{e('trial')} Пробный период — {days_word(TRIAL_DAYS)}"
        "</blockquote>\n\n"
        "После оплаты бот пришлёт ключ — просто вставьте его в приложение "
        "(инструкция в меню ниже) 🔑"
    )


def default_about() -> str:
    return (
        f"{e('about')} <b>О нас</b>\n\n"
        "<b>🌎🛰️ SUSLIK_VPN</b> создан в 2026 году. Сервис работает на быстром и современном "
        "протоколе <b>VLESS Reality</b> с дополнительной маскировкой трафика — поэтому он стабильно "
        "работает даже в странах с жёсткими блокировками, включая Россию.\n\n"
        "🌍 Серверы размещены по всему миру: на любом тарифе, даже пробном, вы получаете полный доступ.\n\n"
        "📱 Подключение через популярные приложения (Happ, v2rayNG, Streisand и другие) — "
        "подробности в разделе «Инструкция». Никаких сложных настроек.\n\n"
        "🔒 Весь трафик зашифрован. Мы не храним логи и не видим, какие сайты вы посещаете.\n\n"
        "🛒 Мы — часть проекта <b>SUSLIK</b>. Рядом с VPN работает <b>SUSLIK_SHOP</b> — магазин "
        "качественных Telegram-аккаунтов с автовыдачей. Одна команда и одна поддержка: " + _support()
    )


def default_privileges() -> str:
    best = max(discount_pct(p) for p in PLANS.values())
    trial = (f"Пробный период {days_word(TRIAL_DAYS)}</b> — бесплатно за подписку на наш канал"
             if config.CHANNEL_ID else f"Пробный период {days_word(TRIAL_DAYS)}</b> — бесплатно")
    return (
        "💎 <b>Привилегии SUSLIK_VPN</b>\n\n"
        f"{e('unlimited')} <b>Безлимитный трафик</b> — без ограничений по скорости и объёму\n"
        f"{e('trial')} <b>{trial}\n"
        f"💸 <b>Скидка до −{best}%</b> на длинные тарифы\n"
        "➕ <b>Продление без потерь</b> — оплаченные дни добавляются к текущей подписке\n"
        f"{e('reissue')} <b>Перевыпуск ключа</b> в один клик, если ключ попал не в те руки\n"
        "📱 <b>Все платформы:</b> iOS, Android, Windows, macOS\n"
        f"{e('pay')} <b>Оплата</b> через СБП и Telegram Stars ⭐\n"
        "⏰ <b>Напоминание</b> об окончании подписки\n"
        "🛒 <b>Бонус:</b> магазин Telegram-аккаунтов SUSLIK_SHOP от той же команды\n"
        f"🤝 <b>Поддержка:</b> {_support()}"
    )


def default_instructions() -> str:
    return (
        f"{e('guide')} <b>Инструкция по подключению</b>\n\n"
        f"1. Откройте «{e('keys')} Мои ключи» и скопируйте ссылку-ключ.\n"
        "2. Выберите свою платформу ниже — там список приложений и шаги подключения."
    )


def default_ios() -> str:
    return (
        f"{e('ios')} <b>Подключение на iOS</b>\n\n"
        "<b>Приложения:</b>\n"
        "• <b>Happ</b> — App Store\n"
        "• Streisand — App Store\n"
        "• FoXray — App Store\n\n"
        "1. Скопируйте ссылку из «🔑 Мои ключи» → откройте приложение\n"
        "2. Добавить конфигурацию → Import from Clipboard\n"
        "3. Нажмите Connect"
    )


def default_android() -> str:
    return (
        f"{e('android')} <b>Подключение на Android</b>\n\n"
        "<b>Приложения:</b>\n"
        "• <b>Happ</b> — Google Play / APK на GitHub\n"
        "• v2rayNG — Google Play\n"
        "• NekoBox — GitHub\n\n"
        "1. Скопируйте ссылку из «🔑 Мои ключи» → откройте приложение\n"
        "2. + → Import config from Clipboard\n"
        "3. Нажмите ▷ для подключения"
    )


def default_windows() -> str:
    return (
        f"{e('windows')} <b>Подключение на Windows</b>\n\n"
        "<b>Приложения:</b>\n"
        "• <b>Happ</b> — сайт happ.su\n"
        "• v2rayN — GitHub\n"
        "• NekoRay — GitHub\n\n"
        "1. Скопируйте ссылку из «🔑 Мои ключи» → откройте программу\n"
        "2. Servers → Import bulk URL from clipboard\n"
        "3. ПКМ на сервере → Set as active → включите System Proxy"
    )


def default_macos() -> str:
    return (
        f"{e('macos')} <b>Подключение на macOS</b>\n\n"
        "<b>Приложения:</b>\n"
        "• <b>Happ</b> — App Store\n"
        "• V2Box — App Store\n"
        "• Hiddify — GitHub\n\n"
        "1. Скопируйте ссылку из «🔑 Мои ключи» → откройте приложение\n"
        "2. + → Import from Clipboard\n"
        "3. Нажмите Connect"
    )


def default_payments() -> str:
    return (
        f"{e('pay')} <b>Способы оплаты</b>\n\n"
        f"• <b>СБП</b> — оплата в рублях (₽) через приложение вашего банка\n"
        f"• <b>Telegram Stars ⭐</b> — оплата звёздами прямо в Telegram "
        f"(курс: 1 ⭐ = {config.STARS_RUB_RATE:g} ₽)\n\n"
        "Другие валюты пока не подключены."
    )


def default_legal() -> str:
    return (
        "📄 <b>Юридическая информация</b>\n\n"
        "Используя SUSLIK_VPN, вы соглашаетесь с условиями предоставления услуг.\n\n"
        "• Сервис предоставляется «как есть», без гарантий бесперебойной работы "
        "в 100% случаев — качество связи может зависеть от сети оператора.\n"
        "• Оплаченные периоды подписки не подлежат возврату, за исключением "
        "случаев полной технической неработоспособности сервиса по нашей вине.\n"
        "• Мы не храним логи посещаемых ресурсов и не передаём данные третьим лицам.\n"
        "• Запрещено использовать сервис для незаконной деятельности.\n\n"
        "По вопросам — раздел «Помощь» или команда /help."
    )


DEFAULTS = {
    "start": default_start, "about": default_about, "privileges": default_privileges,
    "instructions": default_instructions, "ios": default_ios, "android": default_android,
    "windows": default_windows, "macos": default_macos, "payments": default_payments,
    "legal": default_legal,
}


def get(name: str, first_name: str = None) -> str:
    """Текст экрана: свой (из /design) или стандартный. В {name} подставляется имя пользователя."""
    custom = ui.setting(f"text:{name}")
    if custom:
        # анимация выключена → оставляем обычные эмодзи вместо <tg-emoji>
        text = custom if ui.premium_on() else _TG_EMOJI.sub(r"\1", custom)
    else:
        text = DEFAULTS[name]()
    if first_name is not None:
        text = text.replace("{name}", html.escape(first_name))
    return text


# ── Динамические экраны ──────────────────────────────────────────────
def plans_text() -> str:
    base_rate = PLANS["1m"]["price"] / (PLANS["1m"]["days"] / 30)
    lines = [
        f"{e('plans')} <b>Выберите срок подписки</b>\n",
        "Чем больше срок — тем ниже цена за месяц.\n",
    ]
    for plan in PLANS.values():
        per_month = plan["price"] / (plan["days"] / 30)
        disc = discount_pct(plan)
        tag = f" 🎁 −{disc}%" if disc > 0 else ""
        lines.append(
            f"📦 <b>{plan['title']}</b> — <b>{plan['price']}₽</b>{tag}\n"
            f"   ♾ Безлимитный трафик · ~{per_month:.0f}₽/мес\n"
        )
    lines.append(f"{e('pay')} Оплата: СБП или ⭐ Telegram Stars")
    return "\n".join(lines)


def key_block(link) -> str:
    if link:
        return f"Ваш ключ:\n<code>{html.escape(link)}</code>"
    return "Ключ появится в разделе «🔑 Мои ключи» в течение минуты. Если его нет — напишите в поддержку."


def paid_text(new_expire: int, link) -> str:
    return (
        "✅ <b>Оплата прошла!</b>\n\n"
        f"Подписка активна до <b>{fmt_date(new_expire)}</b>\n\n"
        f"{key_block(link)}\n\n"
        "Как подключиться — в меню «📖 Инструкция»."
    )


def trial_text(link) -> str:
    return (
        f"🎁 <b>Пробный период на {days_word(TRIAL_DAYS)} активирован!</b>\n\n"
        f"{key_block(link)}\n\n"
        "Как подключиться — в меню «📖 Инструкция»."
    )


def mykeys_text(expires_at: int, link) -> str:
    now = time.time()
    if expires_at > now:
        left = int((expires_at - now) // 86400)
        status = f"🟢 активна (осталось: {days_word(left)})" if left >= 1 else "🟢 активна (меньше суток)"
    else:
        status = "🔴 истекла"
    return (
        f"{e('keys')} <b>Ваш ключ</b>\n\n"
        f"Статус: {status}\n"
        f"Действует до: {fmt_date(expires_at)}\n\n"
        f"{key_block(link)}"
    )
