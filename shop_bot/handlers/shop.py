import html

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

import config
import database as db
from utils import texts, ui
from utils.checker import get_login_code
from utils.notify import notify_admin, user_tag
from utils.ui import back_kb, btn, e

router = Router()

@router.callback_query(F.data == "instruction")
async def instruction_menu(callback: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn("Вход в аккаунт", "shop", cb="instr_acc", style="primary")],
        [btn("Подключение VPN", "vpn", cb="instr_vpn", style="primary")],
        [btn("Пополнение баланса", "topup", cb="instr_pay", style="success")],
        [btn("Назад", "back", cb="back_main")],
    ])
    await ui.edit(callback, texts.instruction_menu(), kb)


@router.callback_query(F.data == "instr_acc")
async def instr_account(callback: CallbackQuery):
    await ui.edit(callback, texts.get("instruction"), back_kb("instruction"))


@router.callback_query(F.data == "instr_pay")
async def instr_pay(callback: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn("Пополнить сейчас", "topup", cb="enter_topup_amount", style="success")],
        [btn("Назад", "back", cb="instruction")],
    ])
    await ui.edit(callback, texts.get("pay"), kb)


@router.callback_query(F.data == "instr_vpn")
async def instr_vpn(callback: CallbackQuery):
    rows = []
    if config.VPN_LINK:
        rows.append([btn("Открыть VPN-бот", "vpn", url=config.VPN_LINK, style="primary")])
    rows.append([btn("Назад", "back", cb="instruction")])
    await ui.edit(callback, texts.get("vpn"), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "empty")
async def empty_handler(callback: CallbackQuery):
    await callback.answer("Этого товара сейчас нет в наличии 😔")


@router.callback_query(F.data == "catalog")
async def catalog_handler(callback: CallbackQuery):
    counts = await db.get_available_counts()
    text, items = texts.catalog(counts, is_admin=callback.from_user.id == config.ADMIN_ID)

    rows, row = [], []
    for country, cb in items:                       # кнопки по 2 в ряд: «🇺🇸 США»
        row.append(btn(country, f"c:{country}", cb=cb,
                       style="success" if cb.startswith("buy_") else None))   # зелёная — есть в наличии
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([btn("Назад", "back", cb="back_main")])
    await ui.edit(callback, text, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("buy_"))
async def buy_process(callback: CallbackQuery):
    country = callback.data.removeprefix("buy_")
    price = config.PRICES.get(country)
    if price is None:
        await callback.answer("❌ Товар не найден.", show_alert=True)
        return

    uid = callback.from_user.id
    status, acc = await db.buy_account(uid, country, price)  # атомарно: проверка баланса + выдача

    if status == "no_funds":
        await callback.answer("❌ Недостаточно средств! Пополните баланс.", show_alert=True)
        return
    if status == "no_stock":
        await callback.answer("❌ Товар закончился.", show_alert=True)
        return

    acc_id, phone, two_fa = acc
    text = (
        f"✅ <b>Успешная покупка!</b>\n\n"
        f"🌍 Страна: {html.escape(country)}\n"
        f"📱 Номер: <code>{html.escape(phone)}</code>\n"
        f"🔐 Пароль (2FA): <code>{html.escape(str(two_fa))}</code>\n\n"
        f"{texts.get('instruction')}"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn("Получить код", "code", cb=f"getcode_{acc_id}", style="primary")],
        [btn("В меню", "back", cb="back_main")],
    ])
    await ui.edit(callback, text, kb)

    # Уведомление админу
    left = (await db.get_available_counts()).get(country, 0)
    await notify_admin(
        callback.bot,
        f"🛒 <b>Покупка</b>\n"
        f"👤 {await user_tag(callback.bot, uid)}\n"
        f"🌍 {html.escape(country)} — {price} ₽\n"
        f"📱 <code>{html.escape(phone)}</code>\n"
        f"📦 Осталось: {left} шт." + ("\n⚠️ <b>Закончились!</b>" if left == 0 else "")
    )


@router.callback_query(F.data.startswith("getcode_"))
async def get_code_handler(callback: CallbackQuery):
    try:
        acc_id = int(callback.data.removeprefix("getcode_"))
    except ValueError:
        await callback.answer()
        return

    # код выдаём только тому, кто купил этот аккаунт (или админу)
    acc_data = await db.get_account_for_buyer(
        acc_id, callback.from_user.id, is_admin=callback.from_user.id == config.ADMIN_ID)
    if not acc_data:
        await callback.answer("❌ Аккаунт не найден.", show_alert=True)
        return

    await callback.answer("⏳ Подключаемся к сессии, ищем код...")
    phone, country = acc_data
    result = await get_login_code(phone, country, bot=callback.bot, buyer_id=callback.from_user.id)
    await callback.message.answer(f"📱 Для номера <code>{html.escape(phone)}</code>:\n{result}")
