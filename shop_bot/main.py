import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
from aiogram.types import BotCommand, BotCommandScopeChat
from yookassa import Configuration

import config
import database
from handlers import admin, shop, user
from utils import ui
from utils.payments import poll_pending


async def setup_commands(bot: Bot):
    user_cmds = [
        BotCommand(command="start", description="Главное меню"),
        BotCommand(command="help", description="Помощь"),
    ]
    await bot.set_my_commands(user_cmds)

    if config.ADMIN_ID:
        admin_cmds = user_cmds + [
            BotCommand(command="stock", description="Остатки аккаунтов"),
            BotCommand(command="design", description="Оформление: эмодзи, тексты"),
            BotCommand(command="del", description="Удалить аккаунт"),
            BotCommand(command="cancel", description="Отменить действие"),
        ]
        try:
            await bot.set_my_commands(admin_cmds, scope=BotCommandScopeChat(chat_id=config.ADMIN_ID))
        except Exception as ex:   # админ ещё не нажимал /start у бота
            logging.warning("admin commands not set: %s", ex)


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN не задан в .env")
    if not config.ADMIN_ID:
        logging.warning("ADMIN_ID не задан или не число — админ-функции и уведомления отключены")

    await database.init_db()
    await ui.load_settings()   # оформление, заданное через /design
    Configuration.configure(config.YOOKASSA_SHOP_ID, config.YOOKASSA_SECRET_KEY)

    bot = Bot(token=config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    # SimpleEventIsolation: апдейты одного юзера обрабатываются по очереди (нет гонок в FSM)
    dp = Dispatcher(storage=MemoryStorage(), events_isolation=SimpleEventIsolation())
    dp.include_routers(admin.router, user.router, shop.router)

    await setup_commands(bot)
    poller = asyncio.create_task(poll_pending(bot))   # авто-зачисление оплаченных платежей

    print("🐹 SUSLIK SHOP запущен!")
    try:
        await dp.start_polling(bot)
    finally:
        poller.cancel()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
