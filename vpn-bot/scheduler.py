import logging
import time

from apscheduler.schedulers.asyncio import AsyncIOScheduler

import database as db
import keyboards as kb
import marzban
import payments
import ui

REMIND_BEFORE = 2 * 86400     # напоминаем за 2 суток до окончания


async def check_expirations(bot):
    """Отключает истёкшие подписки и один раз сообщает об этом пользователю."""
    for user in await db.get_expired_unnotified(int(time.time())):
        username = user["marzban_username"]
        try:
            existing = await marzban.get_marzban_user(username)
            if existing and existing.get("status") != "disabled":
                await marzban.disable_user(username)
        except Exception:
            logging.exception("expire %s failed (повторим позже)", username)
            continue
        await db.mark_expired_notified(user["tg_id"])
        await ui.send_sticker(bot, user["tg_id"], "expired")
        try:
            await bot.send_message(
                user["tg_id"],
                "⛔ <b>Ваша подписка истекла.</b>\nПродлите её, чтобы VPN снова заработал.",
                reply_markup=kb.renew_kb(),
            )
        except Exception:
            pass


async def send_reminders(bot):
    """Один раз напоминает, что подписка скоро закончится."""
    now = int(time.time())
    for user in await db.get_expiring(now, now + REMIND_BEFORE):
        await db.mark_reminded(user["tg_id"])
        try:
            await bot.send_message(
                user["tg_id"],
                f"⏰ <b>Подписка скоро закончится</b>\nДействует до {ui.fmt_date(user['expires_at'])}. "
                "Продлите заранее — оплаченные дни добавятся к текущим.",
                reply_markup=kb.renew_kb(),
            )
        except Exception:
            pass


def start_scheduler(bot):
    scheduler = AsyncIOScheduler()
    opts = {"max_instances": 1, "coalesce": True}
    scheduler.add_job(check_expirations, "interval", minutes=5, args=[bot], **opts)
    scheduler.add_job(send_reminders, "interval", minutes=30, args=[bot], **opts)
    scheduler.add_job(payments.payments_job, "interval", seconds=30, args=[bot], **opts)
    scheduler.start()
    return scheduler
