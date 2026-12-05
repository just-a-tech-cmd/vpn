import asyncio
import logging
import math
import uuid

from yookassa import Configuration, Payment

import config
import database as db
import marzban
import texts
import ui
from config import PLANS, YOOKASSA_SECRET_KEY, YOOKASSA_SHOP_ID
from keyboards import after_pay_kb
from notify import notify_admins, user_tag

Configuration.account_id = YOOKASSA_SHOP_ID
Configuration.secret_key = YOOKASSA_SECRET_KEY

_activation_lock = asyncio.Lock()     # подписку по одному платежу выдаём строго по очереди
_failed_notified: set = set()         # админу о сбое выдачи пишем один раз на платёж


def stars_for(price: float) -> int:
    return max(1, math.ceil(price / config.STARS_RUB_RATE))


def _create_sync(amount: float, description: str, bot_username: str, user_id: int):
    params = {
        "amount": {"value": f"{amount:.2f}", "currency": "RUB"},
        "confirmation": {"type": "redirect", "return_url": f"https://t.me/{bot_username}"},
        "capture": True,
        "description": description,
        "metadata": {"user_id": str(user_id)},
    }
    if config.YOOKASSA_FORCE_SBP:
        params["payment_method_data"] = {"type": "sbp"}
    payment = Payment.create(params, str(uuid.uuid4()))
    return payment.id, payment.confirmation.confirmation_url


async def create_sbp_payment(amount: float, description: str, bot_username: str, user_id: int):
    """Возвращает (payment_id, confirmation_url). SDK ЮKassa синхронный — гоняем в потоке."""
    return await asyncio.to_thread(_create_sync, amount, description, bot_username, user_id)


async def _yk_status(payment_id: str) -> str:
    payment = await asyncio.to_thread(Payment.find_one, payment_id)
    return payment.status


async def activate_paid(bot, payment_id: str, notify_user: bool = True):
    """Выдаёт подписку по оплаченному платежу (статус paid) ровно один раз.
    Возвращает (status, data): activated | already | activation_failed | unknown | <другой статус>."""
    async with _activation_lock:
        row = await db.get_payment(payment_id)
        if row is None:
            return "unknown", None
        if row["status"] == "succeeded":
            return "already", None
        if row["status"] != "paid":
            return row["status"], None

        tg_id = row["tg_id"]
        plan = PLANS.get(row["plan_key"])
        if plan is None:
            if payment_id not in _failed_notified:
                _failed_notified.add(payment_id)
                await notify_admins(
                    bot, f"⚠️ <b>Оплата за неизвестный тариф</b> <code>{row['plan_key']}</code>\n"
                         f"👤 {await user_tag(bot, tg_id)}\nПлатёж: <code>{payment_id}</code>\n"
                         "Выдай подписку вручную: /grant &lt;id&gt; &lt;дней&gt;")
            return "activation_failed", None

        username = marzban.username_for(tg_id)
        try:
            await db.create_user(tg_id, username)
            new_expire = await marzban.extend_user(username, plan["days"])
        except Exception:
            logging.exception("activation failed for payment %s", payment_id)
            if payment_id not in _failed_notified:
                _failed_notified.add(payment_id)
                await notify_admins(
                    bot, f"🚨 <b>Оплата получена, но подписка не выдана</b>\n"
                         f"👤 {await user_tag(bot, tg_id)}\nТариф: {plan['title']}\n"
                         f"Платёж: <code>{payment_id}</code>\n"
                         "Бот будет пробовать снова каждые 30 секунд. Проверь Marzban.")
            return "activation_failed", None

        await db.set_expires(tg_id, new_expire)
        await db.set_payment_status(payment_id, "succeeded")
        link = await marzban.get_subscription_link(username)

        method = "⭐ Telegram Stars" if payment_id.startswith("stars:") else "СБП (ЮKassa)"
        await notify_admins(
            bot,
            f"💰 <b>Новая оплата</b>\n"
            f"👤 {await user_tag(bot, tg_id)}\n"
            f"📦 {plan['title']} — {plan['price']}₽ · {method}\n"
            f"📅 Действует до: {ui.fmt_date(new_expire)}"
        )
        if notify_user:
            await ui.send_sticker(bot, tg_id, "paid")
            try:
                await bot.send_message(tg_id, texts.paid_text(new_expire, link), reply_markup=after_pay_kb())
            except Exception as ex:
                logging.warning("paid message to %s failed: %s", tg_id, ex)
        return "activated", {"new_expire": new_expire, "link": link}


async def process_payment(bot, payment_id: str, notify_user: bool = True):
    """Платёж ЮKassa: спрашиваем статус, при успехе (один раз) выдаём подписку.
    Возвращает (status, data): activated | already | pending | canceled | activation_failed | error | unknown."""
    row = await db.get_payment(payment_id)
    if row is None:
        return "unknown", None
    if row["status"] == "succeeded":
        return "already", None
    if row["status"] == "canceled":
        return "canceled", None

    if row["status"] == "pending":
        try:
            status = await _yk_status(payment_id)
        except Exception:
            logging.exception("yookassa find_one failed")
            return "error", None
        if status == "canceled":
            await db.cancel_payment(payment_id)
            return "canceled", None
        if status != "succeeded":
            return "pending", None
        await db.claim_payment(payment_id)     # pending → paid (если уже занял другой вызов — не страшно)

    return await activate_paid(bot, payment_id, notify_user)


async def payments_job(bot):
    """Фоновая проверка: оплатили и закрыли бота — подписка всё равно выдастся.
    Заодно повторяет выдачу по платежам, которые уже оплачены, но Marzban был недоступен."""
    for pid in await db.get_recent_pending():
        try:
            await process_payment(bot, pid, notify_user=True)
        except Exception:
            logging.exception("payments_job: pending %s", pid)
        await asyncio.sleep(0.3)
    for pid in await db.get_payment_ids_by_status("paid"):
        try:
            await activate_paid(bot, pid, notify_user=True)
        except Exception:
            logging.exception("payments_job: paid %s", pid)
