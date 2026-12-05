import asyncio
import html
import json
import logging
import re
from datetime import datetime, timedelta, timezone

from telethon import TelegramClient, errors, functions

import config
from utils.notify import notify_admin

CODE_MAX_AGE = timedelta(minutes=10)   # старые коды не отдаём
_locks: dict = {}                      # один запрос на номер одновременно (иначе sqlite-сессия "locked")


def _errs(*names):
    return tuple(getattr(errors, n) for n in names if hasattr(errors, n))


REVOKED = _errs("AuthKeyUnregisteredError", "SessionRevokedError", "SessionExpiredError")
BANNED = _errs("UserDeactivatedError", "UserDeactivatedBanError", "PhoneNumberBannedError")
DUPLICATED = _errs("AuthKeyDuplicatedError")


def _extract_code(text: str):
    m = re.search(r'(?i)(?:code|код)\D{0,12}(\d{5})', text) or re.search(r'\b(\d{5})\b', text)
    return m.group(1) if m else None


async def get_login_code(phone: str, country: str, bot=None, buyer_id=None) -> str:
    lock = _locks.setdefault(phone, asyncio.Lock())
    if lock.locked():
        return "⏳ Запрос уже выполняется, подождите несколько секунд."
    async with lock:
        return await _fetch_code(phone, country, bot, buyer_id)


async def _dead_session(bot, phone, country, buyer_id, ex, user_text):
    """Сессия не работает: пишем причину в лог и сообщаем админу."""
    name = type(ex).__name__
    logging.warning("session %s (%s) unusable: %s", phone, country, name)
    if bot is not None:
        await notify_admin(
            bot,
            f"⚠️ <b>Сессия не работает</b>\n"
            f"📱 <code>{html.escape(phone)}</code> ({html.escape(country)})\n"
            f"👤 покупатель: <code>{buyer_id}</code>\n"
            f"Причина: <code>{html.escape(name)}</code>"
        )
    return user_text


async def _fetch_code(phone: str, country: str, bot, buyer_id) -> str:
    session_path = f"sessions/{phone}"

    # Читаем JSON для маскировки
    try:
        with open(f"{session_path}.json", 'r', encoding='utf-8') as f:
            session_data = json.load(f)
    except FileNotFoundError:
        return "❌ Ошибка: Файл .json не найден на сервере."
    except ValueError:
        return "❌ Ошибка: Файл .json повреждён."

    proxy = None
    if config.PROXY_HOST and config.PROXY_PASS_TEMPLATE:
        iso_code = config.COUNTRIES_ISO.get(country, "US")
        proxy = {
            'proxy_type': 'socks5',
            'addr': config.PROXY_HOST,
            'port': config.PROXY_PORT,
            'username': config.PROXY_USER,
            'password': config.PROXY_PASS_TEMPLATE.format(iso_code)
        }

    client = TelegramClient(
        session_path,
        api_id=session_data.get('app_id', 2040),
        api_hash=session_data.get('app_hash', 'b18441a1ff607e10a989891a5462e627'),
        device_model=session_data.get('device', 'Android'),
        system_version=session_data.get('sdk', '10.0'),
        app_version=session_data.get('app_version', '1.0'),
        lang_code=session_data.get('lang_pack', 'en'),
        system_lang_code=session_data.get('system_lang_pack', 'en-US'),
        proxy=proxy
    )

    try:
        await asyncio.wait_for(client.connect(), timeout=30)

        # Проверяем сессию запросом напрямую — так видна настоящая причина, а не просто «не авторизован»
        try:
            await client(functions.updates.GetStateRequest())
        except errors.FloodWaitError as ex:
            return f"⏳ Telegram просит подождать {ex.seconds} сек. Попробуйте позже."
        except DUPLICATED as ex:
            return await _dead_session(bot, phone, country, buyer_id, ex,
                                       "❌ Telegram сбросил сессию (её использовали с другого адреса). Напишите администратору.")
        except BANNED as ex:
            return await _dead_session(bot, phone, country, buyer_id, ex,
                                       "❌ Аккаунт заблокирован или удалён Telegram. Напишите администратору.")
        except REVOKED as ex:
            return await _dead_session(bot, phone, country, buyer_id, ex,
                                       "❌ Сессия отозвана: аккаунт вышел с этого устройства. Напишите администратору.")
        except errors.RPCError as ex:
            return await _dead_session(bot, phone, country, buyer_id, ex,
                                       f"⚠️ Telegram вернул ошибку ({type(ex).__name__}). Попробуйте позже или напишите администратору.")

        now = datetime.now(timezone.utc)
        async for message in client.iter_messages(777000, limit=5):
            if not message.message:
                continue
            if now - message.date > CODE_MAX_AGE:
                break  # дальше только старее
            code = _extract_code(message.message)
            if code:
                return f"✅ Ваш код: <code>{code}</code>"
        return "⏳ Свежего кода пока нет. Запросите код в Telegram Web, подождите минуту и нажмите кнопку снова."
    except asyncio.TimeoutError:
        return "⚠️ Не удалось подключиться (таймаут). Попробуйте через минуту."
    except Exception:
        logging.exception("get_login_code failed for %s", phone)
        return "⚠️ Ошибка соединения. Попробуйте через минуту или напишите администратору."
    finally:
        await client.disconnect()
