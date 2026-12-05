"""Тексты бота. Стандартные ниже; админ может заменить их из бота (/design → Тексты)."""
import html
import re

import config
from utils import ui
from utils.ui import e

LABELS = {
    "main": "Приветствие (/start)",
    "about": "«О нас»",
    "instruction": "Инструкция по входу в аккаунт",
    "vpn": "Инструкция по подключению VPN",
    "pay": "Инструкция: пополнение баланса",
}

_TG_EMOJI = re.compile(r'<tg-emoji emoji-id="\d+">(.*?)</tg-emoji>', re.S)


def default_main() -> str:
    return (
        f"{e('brand')} Добро пожаловать в <b>SUSLIK_SHOP</b>!\n\n"
        "<b>У нас вы найдете:</b>\n"
        "📱 Качественные номера (аккаунты) Telegram\n"
        "🔐 Быстрый VPN без ограничений\n"
        f"{e('fast')} Мгновенная выдача после оплаты\n"
        "🔑 Получение кодов входа прямо в боте\n"
        f"{e('globe')} {len(config.PRICES)} стран на выбор\n"
        f"{e('shield')} Гарантия валидности на момент выдачи\n"
        f"{e('card')} Оплата через СБП и Telegram Stars ⭐\n"
        f"{e('support')} Быстрая поддержка\n\n"
        "<b>Выберите действие в меню ниже:</b>"
    )


def default_about() -> str:
    return (
        f"{e('about')} <b>Информация о магазине</b>\n\n"
        f"{e('cat')} <b>SUSLIK_SHOP</b> — твой надежный поставщик качественных Telegram-аккаунтов! 🛒\n"
        f"Мы предлагаем проверенные сессии для работы и быстрый VPN без ограничений {e('rocket')}.\n\n"
        "<blockquote>"
        f"{e('fast')} Автовыдача 24/7 — без ожидания и ручной обработки\n"
        f"{e('globe')} {len(config.PRICES)} стран на выбор\n"
        f"{e('shield')} Гарантия валидности на момент выдачи\n"
        f"{e('card')} Оплата через СБП и Telegram Stars ⭐\n"
        f"{e('support')} Быстрая поддержка по любым вопросам"
        "</blockquote>\n\n"
        f"👨‍💻 <b>Администратор:</b> {html.escape(config.ADMIN_USERNAME)}\n"
        "<i>(Техподдержка, вопросы по оплате и заменам)</i>\n\n"
        "❓ <b>Частые вопросы (FAQ):</b>\n\n"
        "🔹 <b>Как пополнить баланс?</b>\n"
        "Откройте «Личный кабинет» → «Пополнить» 💳. "
        "Мы принимаем оплату через СБП и Telegram Stars ⭐.\n\n"
        "🔹 <b>Есть ли гарантия?</b>\n"
        "🛡 Да! Мы гарантируем валидность аккаунта на момент выдачи. Строго следуйте инструкции!\n\n"
        "🔹 <b>Проблема с оплатой?</b>\n"
        "🔄 Если произошла ошибка — просто напишите администратору 🤝."
    )


def default_instruction() -> str:
    return (
        "<b>Инструкция по входу:</b>\n\n"
        "1. Включите качественный ВПН.\n"
        "2. Скопируйте номер аккаунта, который вы купили.\n"
        "3. Откройте веб Telegram: <code>web.telegram.org</code>.\n"
        "4. Введите в веб полученный номер и нажмите «Войти».\n"
        "5. НЕ выходя из графы ввода кода, переключитесь сюда и нажмите кнопку «Получить код».\n"
        "6. Полученный код введите в веб Telegram.\n"
        "7. Первые сутки с момента входа (24 часа) ЗАБУДЬТЕ про аккаунт."
    )


def default_vpn() -> str:
    return (
        "📖 <b>Инструкция по подключению VPN</b>\n\n"
        "Скопируйте ссылку из раздела «🔑 Мои ключи» в VPN-боте, затем выберите приложение для своей платформы:\n\n"
        "📱 <b>iOS:</b>\n"
        "• Happ — App Store\n"
        "• Streisand — App Store\n"
        "• FoXray — App Store\n\n"
        "🤖 <b>Android:</b>\n"
        "• Happ — Google Play / APK на GitHub\n"
        "• v2rayNG — Google Play\n"
        "• NekoBox — GitHub\n\n"
        "🖥 <b>Windows:</b>\n"
        "• Happ — сайт <code>happ.su</code>\n"
        "• v2rayN — GitHub\n\n"
        "<b>Как подключиться:</b>\n"
        "1. Скопируйте ссылку → откройте приложение\n"
        "2. Добавьте конфигурацию → Import from Clipboard\n"
        "3. Нажмите Connect (на Android — ▷)"
    )


def default_pay() -> str:
    return (
        "💳 <b>Как пополнить баланс</b>\n\n"
        "1. Откройте «Личный кабинет» → «Пополнить».\n"
        "2. Введите сумму в рублях.\n"
        "3. Выберите способ оплаты:\n"
        "• <b>СБП</b> — оплата через приложение вашего банка;\n"
        f"• <b>Telegram Stars ⭐</b> — оплата звёздами прямо в Telegram (курс: 1 ⭐ = {config.STARS_RUB_RATE:g} ₽).\n"
        "4. После оплаты баланс зачисляется автоматически, обычно в течение минуты.\n\n"
        "Если деньги не пришли — напишите администратору "
        f"{html.escape(config.ADMIN_USERNAME)}."
    )


DEFAULTS = {
    "main": default_main,
    "about": default_about,
    "instruction": default_instruction,
    "vpn": default_vpn,
    "pay": default_pay,
}


def instruction_menu() -> str:
    return (
        f"{e('guide')} <b>Инструкции</b>\n\n"
        "Выберите, что вас интересует:"
    )


def catalog(counts: dict, is_admin: bool = False):
    """Текст каталога (карточки: флаг + страна + цена, ниже 🟢/🔴) и список (страна, callback)."""
    lines = [f"{e('catalog')} <b>Каталог аккаунтов</b>\n"]
    items = []
    for country, price in config.PRICES.items():
        n = counts.get(country, 0)
        if n > 0:
            status = "🟢 В наличии" + (f" · {n} шт." if is_admin else "")   # точное число видит только админ
            cb = f"buy_{country}"
        else:
            status = "🔴 Нет в наличии"
            cb = "empty"
        lines.append(f"{e(f'c:{country}')} <b>{html.escape(country)}</b> — {price} ₽\n{status}\n")
        items.append((country, cb))
    lines.append("Выберите страну:")
    return "\n".join(lines), items


def get(name: str) -> str:
    custom = ui.setting(f"text:{name}")
    if custom:
        # анимация выключена → оставляем обычные эмодзи вместо <tg-emoji>
        return custom if ui.premium_on() else _TG_EMOJI.sub(r"\1", custom)
    return DEFAULTS[name]()
