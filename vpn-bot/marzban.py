import logging
import time
import uuid as uuid_lib

import aiohttp

from config import MARZBAN_ADMIN_PASS, MARZBAN_ADMIN_USER, MARZBAN_API_URL, MARZBAN_INBOUND

_token_cache = {"token": None, "expires": 0}
_TIMEOUT = aiohttp.ClientTimeout(total=20)


class MarzbanError(Exception):
    """Marzban вернул ошибку или недоступен."""


def username_for(tg_id: int) -> str:
    return f"tg_{tg_id}"


async def _get_token() -> str:
    if _token_cache["token"] and time.time() < _token_cache["expires"]:
        return _token_cache["token"]
    try:
        async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
            async with session.post(
                f"{MARZBAN_API_URL}/api/admin/token",
                data={"username": MARZBAN_ADMIN_USER, "password": MARZBAN_ADMIN_PASS},
            ) as resp:
                data = await resp.json(content_type=None)
    except aiohttp.ClientError as ex:
        raise MarzbanError(f"Marzban недоступен: {ex}") from ex
    if not isinstance(data, dict) or "access_token" not in data:
        raise MarzbanError(f"Marzban не выдал токен (проверь логин/пароль админа): {data}")
    _token_cache["token"] = data["access_token"]
    _token_cache["expires"] = time.time() + 3000
    return _token_cache["token"]


async def _request(method: str, path: str, json=None, retry: bool = True):
    """Запрос к API. Возвращает (status, data). При 401 один раз обновляет токен."""
    headers = {"Authorization": f"Bearer {await _get_token()}"}
    try:
        async with aiohttp.ClientSession(timeout=_TIMEOUT) as session:
            async with session.request(method, f"{MARZBAN_API_URL}{path}", json=json, headers=headers) as resp:
                try:
                    data = await resp.json(content_type=None)
                except Exception:
                    data = None
                status = resp.status
    except aiohttp.ClientError as ex:
        raise MarzbanError(f"Marzban недоступен: {ex}") from ex
    if status == 401 and retry:
        _token_cache["token"] = None
        return await _request(method, path, json=json, retry=False)
    return status, data


async def create_marzban_user(username: str, expire_ts: int) -> dict:
    """Создаёт пользователя в Marzban с новым UUID."""
    payload = {
        "username": username,
        "proxies": {"vless": {"id": str(uuid_lib.uuid4())}},
        "inbounds": {"vless": [MARZBAN_INBOUND]},
        "expire": expire_ts,
        "data_limit": 0,
        "status": "active",
    }
    status, data = await _request("POST", "/api/user", json=payload)
    if status not in (200, 201):
        raise MarzbanError(f"create user {username}: HTTP {status} {data}")
    return data


async def get_marzban_user(username: str):
    status, data = await _request("GET", f"/api/user/{username}")
    if status == 404:
        return None
    if status != 200:
        raise MarzbanError(f"get user {username}: HTTP {status} {data}")
    return data


async def get_subscription_link(username: str):
    """Полная ссылка подписки или None (ошибка не должна ломать выдачу — ключ можно взять позже)."""
    try:
        user_data = await get_marzban_user(username)
    except MarzbanError as ex:
        logging.warning("subscription link: %s", ex)
        return None
    if isinstance(user_data, dict):
        sub_url = user_data.get("subscription_url")
        if sub_url:
            return f"{MARZBAN_API_URL}{sub_url}" if sub_url.startswith("/") else sub_url
    return None


async def update_user(username: str, payload: dict) -> dict:
    status, data = await _request("PUT", f"/api/user/{username}", json=payload)
    if status != 200:
        raise MarzbanError(f"update user {username}: HTTP {status} {data}")
    return data


async def update_expire(username: str, expire_ts: int) -> dict:
    """Новый срок + статус active (иначе отключённый после истечения пользователь не заработает после оплаты)."""
    return await update_user(username, {"expire": expire_ts, "status": "active"})


async def disable_user(username: str) -> dict:
    return await update_user(username, {"status": "disabled"})


async def extend_user(username: str, days: int) -> int:
    """Продлевает подписку на N дней (создаёт пользователя, если его нет). Возвращает новый expire."""
    existing = await get_marzban_user(username)
    now = int(time.time())
    current = (existing.get("expire") or 0) if existing else 0
    new_expire = (current if current > now else now) + days * 86400   # активную подписку продлеваем, истёкшую считаем от сегодня
    if existing:
        await update_expire(username, new_expire)
    else:
        await create_marzban_user(username, new_expire)
    return new_expire


async def reissue_key(username: str):
    """Новый UUID + отзыв старой ссылки подписки. Возвращает новую ссылку."""
    await update_user(username, {
        "proxies": {"vless": {"id": str(uuid_lib.uuid4())}},
        "inbounds": {"vless": [MARZBAN_INBOUND]},
    })
    status, data = await _request("POST", f"/api/user/{username}/revoke_sub")
    if status not in (200, 201):
        logging.warning("revoke_sub %s: HTTP %s %s", username, status, data)
    return await get_subscription_link(username)
