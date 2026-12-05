
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
from aiogram.types import BotCommand, BotCommandScopeChat

import admin
import config
import database as db
import ui
from handlers import router
from scheduler import start_scheduler


async def set_commands(bot: Bot):
    user_cmds = [
        BotCommand(command="start", description="🚀 Старт"),
        BotCommand(command="currency", description="💱 Способы оплаты"),
        BotCommand(command="legal", description="📄 Юридическая информация"),
        BotCommand(command="help", description="🆘 Помощь"),
    ]
    await bot.set_my_commands(user_cmds)

    admin_cmds = user_cmds + [
        BotCommand(command="design", description="🎨 Оформление"),
        BotCommand(command="stats", description="📊 Статистика"),
        BotCommand(command="grant", description="🎁 Выдать доступ"),
        BotCommand(command="cancel", description="✖️ Отменить действие"),
    ]
    for admin_id in config.ADMIN_IDS:
        try:
            await bot.set_my_commands(admin_cmds, scope=BotCommandScopeChat(chat_id=admin_id))
        except Exception as ex:      # админ ещё не нажимал /start у бота
            logging.warning("admin commands not set for %s: %s", admin_id, ex)


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN не задан в .env")
    if not config.ADMIN_IDS:
        logging.warning("ADMIN_IDS не задан — админ-команды и уведомления отключены")

    await db.init_db()
    await ui.load_settings()          # оформление, заданное через /design

    bot = Bot(token=config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    # SimpleEventIsolation: апдейты одного юзера обрабатываются по очереди (нет гонок в FSM)
    dp = Dispatcher(storage=MemoryStorage(), events_isolation=SimpleEventIsolation())
    dp.include_routers(admin.router, router)

    await set_commands(bot)
    scheduler = start_scheduler(bot)

    # Важно: НЕ сбрасываем накопленные апдейты (drop_pending_updates) — иначе оплата звёздами,
    # пришедшая во время перезапуска бота, потеряется.
    await bot.delete_webhook(drop_pending_updates=False)
    print("🌎 SUSLIK VPN запущен!")
    try:
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown(wait=False)
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
