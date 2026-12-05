import html
import logging

from config import ADMIN_IDS


async def user_tag(bot, user_id: int) -> str:
    """Имя (@username, id) пользователя для сообщений админам."""
    try:
        chat = await bot.get_chat(user_id)
        name = html.escape(chat.full_name or str(user_id))
        uname = f"@{chat.username}" if chat.username else "без username"
        return f"{name} ({uname}, <code>{user_id}</code>)"
    except Exception:
        return f"<code>{user_id}</code>"


async def notify_admins(bot, text: str):
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text)
        except Exception as ex:
            logging.warning("notify_admins(%s): %s", admin_id, ex)
