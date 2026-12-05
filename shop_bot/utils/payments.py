import asyncio
import logging

from yookassa import Payment

import database as db
from utils.notify import notify_admin, user_tag


async def finalize_payment(bot, payment_id: str, notify_user: bool = True):
    """Проверяет платёж в ЮKassa и (один раз!) зачисляет деньги.
    Возвращает (status, amount): credited | already | pending | canceled | error"""
    try:
        payment = await asyncio.to_thread(Payment.find_one, payment_id)  # SDK синхронный
    except Exception:
        logging.exception("yookassa find_one failed")
        return "error", 0

    if payment.status == "succeeded":
        res = await db.confirm_payment(payment_id)
        if res is None:
            return "already", 0
        user_id, amount = res
        await notify_admin(
            bot,
            f"💰 <b>Пополнение баланса</b>\n"
            f"👤 {await user_tag(bot, user_id)}\n"
            f"💵 +{amount} ₽"
        )
        if notify_user:
            try:
                await bot.send_message(user_id, f"✅ Баланс пополнен на <b>{amount} ₽</b>!")
            except Exception:
                pass
        return "credited", amount

    if payment.status == "canceled":
        await db.cancel_payment(payment_id)
        return "canceled", 0

    return "pending", 0


async def poll_pending(bot, interval: int = 30):
    """Фоновая проверка: оплатили и закрыли бота — деньги всё равно зачислятся."""
    while True:
        try:
            for pid in await db.get_recent_pending_payments():
                await finalize_payment(bot, pid, notify_user=True)
                await asyncio.sleep(0.5)
        except Exception:
            logging.exception("payments poller")
        await asyncio.sleep(interval)
