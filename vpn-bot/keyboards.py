from aiogram.types import InlineKeyboardMarkup

import config
import texts
import ui
from config import PLANS
from ui import btn

# (ключ, название, цвет кнопки: primary=синяя, success=зелёная, danger=красная, None=обычная)
SOCIALS = [
    ("instagram", "Instagram", "primary"),
    ("tiktok", "TikTok", None),
    ("youtube", "YouTube", "danger"),
]


def _kb(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows])


def support_url() -> str:
    return f"https://t.me/{config.SUPPORT_USERNAME.lstrip('@')}"


def main_menu(trial_available: bool = True) -> InlineKeyboardMarkup:
    rows = [[btn("Тарифы", "plans", cb="plans", style="success")]]
    if trial_available:
        rows.append([btn("Пробный период", "trial", cb="trial", style="primary")])
    rows.append([btn("Мои ключи", "keys", cb="mykeys", style="primary")])
    rows.append([btn("Привилегии", "privileges", cb="privileges")])

    # канал и соцсети — кнопки появляются, только когда ссылки заданы (/design → Ссылки)
    extra = []
    if ui.link("channel"):
        extra.append(btn("Наш канал", "channel", url=ui.link("channel"), style="primary"))
    if any(ui.link(key) for key, _, _ in SOCIALS):
        extra.append(btn("Наши соцсети", "socials", cb="socials"))
    if extra:
        rows.append(extra)
    if ui.link("shop"):
        rows.append([btn("Магазин аккаунтов", "shop", url=ui.link("shop"))])

    rows.append([btn("Инструкция", "guide", cb="instructions")])
    rows.append([btn("О нас", "about", cb="about"), btn("Помощь", "help", url=support_url())])
    return _kb(*rows)


def plans_menu() -> InlineKeyboardMarkup:
    best = max(PLANS, key=lambda k: texts.discount_pct(PLANS[k]))
    rows = []
    for key, plan in PLANS.items():
        disc = texts.discount_pct(plan)
        label = f"📦 {plan['title']} — {plan['price']}₽" + (f" · −{disc}%" if disc > 0 else "")
        rows.append([btn(label, cb=f"buy_{key}", style="success" if key == best and disc > 0 else "primary")])
    rows.append([btn("Назад", "back", cb="back_main")])
    return _kb(*rows)


def pay_methods_kb(plan_key: str, stars: int) -> InlineKeyboardMarkup:
    return _kb(
        [btn("СБП", "sbp", cb=f"paysbp_{plan_key}", style="primary")],
        [btn(f"Telegram Stars · {stars} ⭐", "stars", cb=f"paystars_{plan_key}", style="success")],
        [btn("Назад", "back", cb="plans")],
    )


def pay_check_kb(payment_id: str, url: str) -> InlineKeyboardMarkup:
    return _kb(
        [btn("Оплатить", "sbp", url=url, style="success")],
        [btn("Я оплатил", "check", cb=f"check_{payment_id}", style="primary")],
        [btn("Назад", "back", cb="plans")],
    )


def after_pay_kb() -> InlineKeyboardMarkup:
    return _kb(
        [btn("Мои ключи", "keys", cb="mykeys", style="primary")],
        [btn("В меню", "back", cb="back_main")],
    )


def mykeys_kb() -> InlineKeyboardMarkup:
    return _kb(
        [btn("Продлить", "renew", cb="plans", style="success")],
        [btn("Перевыпустить ключ", "reissue", cb="reissue"), btn("История платежей", "history", cb="history")],
        [btn("Назад", "back", cb="back_main")],
    )


def no_sub_kb(trial_available: bool) -> InlineKeyboardMarkup:
    rows = [[btn("Тарифы", "plans", cb="plans", style="success")]]
    if trial_available:
        rows.append([btn("Пробный период", "trial", cb="trial", style="primary")])
    rows.append([btn("Назад", "back", cb="back_main")])
    return _kb(*rows)


def reissue_confirm_kb() -> InlineKeyboardMarkup:
    return _kb(
        [btn("Да, перевыпустить", "reissue", cb="reissue_yes", style="danger")],
        [btn("Отмена", "back", cb="mykeys")],
    )


def instructions_menu() -> InlineKeyboardMarkup:
    return _kb(
        [btn("iOS", "ios", cb="instr_ios", style="primary"), btn("Android", "android", cb="instr_android", style="success")],
        [btn("Windows", "windows", cb="instr_windows", style="primary"), btn("macOS", "macos", cb="instr_macos")],
        [btn("Мои ключи", "keys", cb="mykeys")],
        [btn("Назад", "back", cb="back_main")],
    )


def instr_back_kb() -> InlineKeyboardMarkup:
    return _kb(
        [btn("Мои ключи", "keys", cb="mykeys", style="primary")],
        [btn("К платформам", "back", cb="instructions")],
    )


def socials_kb() -> InlineKeyboardMarkup:
    rows = [[btn(title, key, url=ui.link(key), style=style)] for key, title, style in SOCIALS if ui.link(key)]
    rows.append([btn("Назад", "back", cb="back_main")])
    return _kb(*rows)


def privileges_kb() -> InlineKeyboardMarkup:
    return _kb(
        [btn("Тарифы", "plans", cb="plans", style="success")],
        [btn("Назад", "back", cb="back_main")],
    )


def trial_subscribe_kb() -> InlineKeyboardMarkup:
    rows = []
    url = ui.link("channel")
    if url:
        rows.append([btn("Подписаться на канал", "channel", url=url, style="primary")])
    rows.append([btn("Проверить подписку", "check", cb="trial", style="success")])
    rows.append([btn("Назад", "back", cb="back_main")])
    return _kb(*rows)


def renew_kb() -> InlineKeyboardMarkup:
    return _kb(
        [btn("Продлить подписку", "renew", cb="plans", style="success")],
        [btn("Мои ключи", "keys", cb="mykeys")],
    )


def back_kb(cb: str = "back_main") -> InlineKeyboardMarkup:
    return ui.back_kb(cb)
