import html
import logging

import config


async def user_tag(bot, user_id: int) -> str:
    """Имя (@username, id) пользователя для сообщений админу."""
    try:
        chat = await bot.get_chat(user_id)
        name = html.escape(chat.full_name or str(user_id))
        uname = f"@{chat.username}" if chat.username else "без username"
        return f"{name} ({uname}, <code>{user_id}</code>)"
    except Exception:
        return f"<code>{user_id}</code>"


async def notify_admin(bot, text: str):
    if not config.ADMIN_ID:
        return
    try:
        await bot.send_message(config.ADMIN_ID, text)
    except Exception as ex:
        logging.warning("notify_admin: %s", ex)
