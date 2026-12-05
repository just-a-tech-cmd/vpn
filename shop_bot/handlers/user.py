import asyncio
import html
import logging
import math
import uuid
from datetime import datetime, timedelta, timezone

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, Message, PreCheckoutQuery
)
from yookassa import Payment

import config
import database as db
from utils import texts, ui
from utils.notify import notify_admin, user_tag
from utils.payments import finalize_payment
from utils.ui import back_kb, btn, e

router = Router()

MIN_TOPUP = 50
MAX_TOPUP = 50000
MSK = timezone(timedelta(hours=3))   # «сегодня» считаем по Москве


class TopupState(StatesGroup):
    waiting_for_amount = State()


# (ключ, название, цвет кнопки: primary=синяя, success=зелёная, danger=красная, None=обычная)
SOCIALS = [
    ("instagram", "Instagram", "primary"),
    ("tiktok", "TikTok", None),
    ("youtube", "YouTube", "danger"),
]


def main_text() -> str:
    return texts.get("main")   # правится из бота: /design → Тексты


def get_main_kb() -> InlineKeyboardMarkup:
    admin_url = f"https://t.me/{config.ADMIN_USERNAME.replace('@', '')}"
    rows = [
        [btn("Купить аккаунт", "shop", cb="catalog", style="success")],
        [btn("Личный кабинет", "profile", cb="profile", style="primary")],
    ]
    if config.VPN_LINK:
        rows.append([btn("Наш VPN", "vpn", url=config.VPN_LINK, style="primary")])
    # канал и соцсети — кнопки появляются, только когда ссылки заданы (/design → Ссылки)
    extra = []
    if ui.link("channel"):
        extra.append(btn("Наш канал", "channel", url=ui.link("channel"), style="primary"))
    if any(ui.link(n) for n, _, _ in SOCIALS):
        extra.append(btn("Наши соцсети", "socials", cb="socials"))
    if extra:
        rows.append(extra)
    rows.append([btn("Инструкция", "guide", cb="instruction")])
    rows.append([btn("О нас", "about", cb="about"), btn("Помощь", "help", url=admin_url)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(CommandStart())
async def start_cmd(message: Message, state: FSMContext):
    await state.clear()
    await db.ensure_user(message.from_user.id)

    # Анимированный стикер приветствия (меняется из бота: /design → Стикер)
    sticker = ui.welcome_sticker()
    if sticker:
        try:
            await message.answer_sticker(sticker)
        except Exception as ex:
            logging.warning("welcome sticker failed: %s", ex)

    await ui.send_screen(message, main_text(), get_main_kb())   # баннер, если задан в /design


@router.message(Command("help"))
async def help_cmd(message: Message):
    text = (
        f"{e('help')} <b>Помощь</b>\n\n"
        "/start — главное меню\n"
        "/help — эта справка\n\n"
        f"Вопросы по оплате и заменам: {html.escape(config.ADMIN_USERNAME)}"
    )
    if message.from_user.id == config.ADMIN_ID:
        text += (
            "\n\n<b>Админ:</b>\n"
            "/stock — точные остатки\n"
            "/design — оформление: эмодзи, тексты, стикер\n"
            "/del — удалить аккаунт\n"
            "/cancel — отменить текущее действие\n"
            "Скинь .session + .json — добавить аккаунт"
        )
    await message.answer(text)


@router.callback_query(F.data == "back_main")
async def back_main(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await ui.edit(callback, main_text(), get_main_kb())


@router.callback_query(F.data == "socials")
async def socials_handler(callback: CallbackQuery):
    rows = [[btn(title, key, url=ui.link(key), style=style)] for key, title, style in SOCIALS if ui.link(key)]
    if not rows:
        await callback.answer("Ссылки пока не добавлены.", show_alert=True)
        return
    rows.append([btn("Назад", "back", cb="back_main")])
    await ui.edit(
        callback,
        f"{e('socials')} <b>Наши соцсети</b>\n\nПодписывайтесь, чтобы быть в курсе новостей магазина:",
        InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data == "about")
async def about_handler(callback: CallbackQuery):
    await ui.edit(callback, texts.get("about"), back_kb())   # правится из бота: /design → Тексты


def _money(x) -> str:
    return f"{x:.2f} ₽"


async def render_profile(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    uid = callback.from_user.id
    user = await db.get_user(uid)
    balance = user[0] if user else 0

    day_start = int(datetime.now(MSK).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    bought, spent_total, spent_today = await db.get_user_stats(uid, day_start)

    username = f"@{html.escape(callback.from_user.username)}" if callback.from_user.username else "—"
    group = "Администратор" if uid == config.ADMIN_ID else "Пользователь"

    # ТУТ МЕНЯТЬ ТЕКСТ ЛИЧНОГО КАБИНЕТА
    text = (
        f"{e('profile')} <b>Личный кабинет</b>\n\n"
        f"💵 Баланс: <b>{_money(balance)}</b>\n\n"
        "📊 <b>Статистика:</b>\n"
        f"• 📱 Аккаунтов куплено: {bought}\n"
        f"• 💸 Потрачено сегодня: {_money(spent_today)}\n"
        f"• 💸 Всего потрачено: {_money(spent_total)}\n\n"
        f"🔢 ID: <code>{uid}</code>\n"
        f"👤 Username: {username}\n"
        f"👥 Группа: {group}"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn("Пополнить", "topup", cb="enter_topup_amount", style="success"),
         btn("Покупки", "purchases", cb="purchases", style="primary")],
        [btn("Главное меню", "back", cb="back_main")],
    ])
    await ui.edit(callback, text, kb, answer=False)


def _country_slot(country: str):
    key = f"c:{country}"
    return key if key in ui.EMOJI else None


@router.callback_query(F.data == "purchases")
async def purchases_handler(callback: CallbackQuery):
    uid = callback.from_user.id
    bought, _, _ = await db.get_user_stats(uid, 0)
    rows = await db.get_purchases(uid, 10)

    if not rows:
        text = f"{e('purchases')} <b>Мои покупки</b>\n\nПока пусто. Загляни в каталог 🛒"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [btn("Купить аккаунт", "shop", cb="catalog", style="success")],
            [btn("Назад", "back", cb="profile")],
        ])
    else:
        text = (
            f"{e('purchases')} <b>Мои покупки</b>\n\n"
            f"Всего куплено: <b>{bought}</b>"
            f"{' (показаны последние 10)' if bought > 10 else ''}\n"
            "Нажми на аккаунт, чтобы увидеть данные и получить код."
        )
        buttons = [[btn(f"{country} · {phone}", _country_slot(country), cb=f"acc_{acc_id}")]
                   for acc_id, country, phone in rows]
        buttons.append([btn("Назад", "back", cb="profile")])
        kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    await ui.edit(callback, text, kb)


@router.callback_query(F.data.startswith("acc_"))
async def account_detail(callback: CallbackQuery):
    try:
        acc_id = int(callback.data.removeprefix("acc_"))
    except ValueError:
        await callback.answer()
        return
    acc = await db.get_account_full(acc_id, callback.from_user.id, callback.from_user.id == config.ADMIN_ID)
    if not acc:
        await callback.answer("Аккаунт больше недоступен.", show_alert=True)
        return
    _, country, phone, two_fa = acc
    text = (
        "📱 <b>Ваш аккаунт</b>\n\n"
        f"🌍 Страна: {html.escape(country)}\n"
        f"📱 Номер: <code>{html.escape(phone)}</code>\n"
        f"🔐 Пароль (2FA): <code>{html.escape(str(two_fa))}</code>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn("Получить код", "code", cb=f"getcode_{acc_id}", style="primary")],
        [btn("Инструкция по входу", "guide", cb="instr_acc")],
        [btn("Назад", "back", cb="purchases")],
    ])
    await ui.edit(callback, text, kb)


@router.callback_query(F.data == "profile")
async def profile_handler(callback: CallbackQuery, state: FSMContext):
    await render_profile(callback, state)
    await callback.answer()


def _parse_amount(raw: str):
    """Сумма пополнения в рублях или None, если не число / вне лимитов."""
    raw = (raw or "").strip()
    if raw.isascii() and raw.isdigit() and MIN_TOPUP <= int(raw) <= MAX_TOPUP:
        return int(raw)
    return None


def _stars_for(amount: int) -> int:
    return max(1, math.ceil(amount / config.STARS_RUB_RATE))


@router.callback_query(F.data == "enter_topup_amount")
async def enter_topup(callback: CallbackQuery, state: FSMContext):
    kb = InlineKeyboardMarkup(inline_keyboard=[[btn("Отмена", cb="profile", style="danger")]])
    await ui.edit(
        callback,
        f"💰 Введите сумму пополнения в рублях (только цифры).\nОт {MIN_TOPUP} до {MAX_TOPUP} ₽.\n\n"
        "Оплата: СБП или ⭐ Telegram Stars.",
        kb
    )
    await state.set_state(TopupState.waiting_for_amount)


@router.message(TopupState.waiting_for_amount, F.text)
async def process_topup_amount(message: Message, state: FSMContext):
    amount = _parse_amount(message.text)
    if amount is None:
        await message.answer(f"❌ Введите сумму цифрами: от {MIN_TOPUP} до {MAX_TOPUP} рублей.")
        return

    await state.clear()
    stars = _stars_for(amount)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn("СБП", "sbp", cb=f"paysbp_{amount}", style="primary")],
        [btn(f"Telegram Stars · {stars} ⭐", "stars", cb=f"paystars_{amount}", style="success")],
        [btn("Отмена", cb="profile", style="danger")],
    ])
    await message.answer(
        f"💳 Пополнение на <b>{amount} ₽</b>\n\nВыберите способ оплаты:\n"
        "• <b>СБП</b> — через приложение вашего банка\n"
        f"• <b>Telegram Stars</b> — {stars} ⭐ (курс: 1 ⭐ = {config.STARS_RUB_RATE:g} ₽)",
        reply_markup=kb
    )


@router.message(TopupState.waiting_for_amount)
async def topup_not_text(message: Message):
    await message.answer("❌ Отправьте сумму цифрами, например: 200")


# ── оплата СБП (ЮKassa) ──
@router.callback_query(F.data.startswith("paysbp_"))
async def pay_sbp(callback: CallbackQuery):
    amount = _parse_amount(callback.data.removeprefix("paysbp_"))
    if amount is None:
        await callback.answer("Неверная сумма. Начните заново.", show_alert=True)
        return
    await callback.answer("Создаём счёт…")

    try:
        me = await callback.bot.me()
        params = {
            "amount": {"value": f"{amount}.00", "currency": "RUB"},
            "confirmation": {"type": "redirect", "return_url": f"https://t.me/{me.username}"},
            "capture": True,
            "description": f"Пополнение SUSLIK_SHOP. ID: {callback.from_user.id}",
            "metadata": {"user_id": str(callback.from_user.id)},
        }
        if config.YOOKASSA_FORCE_SBP:
            params["payment_method_data"] = {"type": "sbp"}
        payment = await asyncio.to_thread(Payment.create, params, str(uuid.uuid4()))  # SDK синхронный
    except Exception:
        logging.exception("yookassa create failed")
        await callback.message.answer("⚠️ Не удалось создать счёт. Попробуйте позже или напишите администратору.")
        return

    await db.create_payment(payment.id, callback.from_user.id, amount)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn("Оплатить", "sbp", url=payment.confirmation.confirmation_url, style="success")],
        [btn("Проверить платеж", cb=f"check_{payment.id}", style="primary")],
        [btn("В профиль", "back", cb="profile")],
    ])
    await ui.edit(
        callback,
        f"🧾 Счет на пополнение: <b>{amount} ₽</b> (СБП) сформирован.\n"
        "После оплаты баланс зачислится автоматически (обычно в течение минуты).",
        kb, answer=False, banner_on=False
    )


# ── оплата звёздами Telegram (XTR) ──
@router.callback_query(F.data.startswith("paystars_"))
async def pay_stars(callback: CallbackQuery):
    amount = _parse_amount(callback.data.removeprefix("paystars_"))
    if amount is None:
        await callback.answer("Неверная сумма. Начните заново.", show_alert=True)
        return
    stars = _stars_for(amount)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Оплатить {stars} ⭐", pay=True)],   # кнопка оплаты должна быть первой
        [btn("В профиль", "back", cb="profile")],
    ])
    try:
        await callback.message.answer_invoice(
            title="Пополнение баланса",
            description=f"Пополнение баланса SUSLIK_SHOP на {amount} ₽",
            payload=f"topup:{amount}",
            currency="XTR",
            prices=[LabeledPrice(label=f"Пополнение {amount} ₽", amount=stars)],
            provider_token="",           # для звёзд пустой
            reply_markup=kb,
        )
    except TelegramBadRequest:
        logging.exception("stars invoice failed")
        await callback.answer("Не удалось создать счёт в звёздах. Попробуйте меньшую сумму или оплатите через СБП.",
                              show_alert=True)
        return
    await callback.answer()
    try:
        await callback.message.delete()      # убираем выбор способа, остаётся счёт
    except TelegramBadRequest:
        pass


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    ok = query.currency == "XTR" and (query.invoice_payload or "").startswith("topup:")
    await query.answer(ok=ok, error_message=None if ok else "Счёт недействителен. Создайте новый в боте.")


@router.message(F.successful_payment)
async def stars_paid(message: Message):
    sp = message.successful_payment
    uid = message.from_user.id
    payload = sp.invoice_payload or ""
    amount = _parse_amount(payload.removeprefix("topup:")) if payload.startswith("topup:") and sp.currency == "XTR" else None

    if amount is None:    # деньги списаны, а понять сумму не можем — сообщаем админу, чтобы не потерять платёж
        await notify_admin(
            message.bot,
            f"⚠️ <b>Платёж звёздами не распознан</b>\n👤 {await user_tag(message.bot, uid)}\n"
            f"{sp.total_amount} {sp.currency}, payload: <code>{html.escape(payload)}</code>\n"
            f"charge_id: <code>{html.escape(sp.telegram_payment_charge_id)}</code>"
        )
        await message.answer("⚠️ Оплата получена, но зачислить автоматически не удалось. Напишите администратору, всё решим.")
        return

    if await db.credit_stars_payment(sp.telegram_payment_charge_id, uid, amount):
        await message.answer(f"✅ Баланс пополнен на <b>{amount} ₽</b>!")
        await notify_admin(
            message.bot,
            f"⭐ <b>Пополнение звёздами</b>\n👤 {await user_tag(message.bot, uid)}\n"
            f"💵 +{amount} ₽ ({sp.total_amount} ⭐)"
        )


@router.callback_query(F.data.startswith("check_"))
async def check_payment(callback: CallbackQuery, state: FSMContext):
    payment_id = callback.data.removeprefix("check_")

    if await db.get_payment_owner(payment_id) != callback.from_user.id:
        await callback.answer("Платёж не найден.", show_alert=True)
        return

    status, amount = await finalize_payment(callback.bot, payment_id, notify_user=False)

    if status == "credited":
        await render_profile(callback, state)
        await callback.answer(f"✅ Баланс пополнен на {amount} ₽!", show_alert=True)
    elif status == "already":
        await callback.answer("Платёж уже зачислен.", show_alert=True)
    elif status == "canceled":
        await callback.answer("❌ Платёж отменён или истёк. Создайте новый счёт.", show_alert=True)
    elif status == "pending":
        await callback.answer("⏳ Платёж еще не прошел.", show_alert=True)
    else:
        await callback.answer("⚠️ Не удалось проверить платёж. Попробуйте чуть позже.", show_alert=True)
