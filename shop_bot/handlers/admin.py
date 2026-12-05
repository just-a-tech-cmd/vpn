import html
import os

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
import database as db
from utils import texts, ui

router = Router()
router.message.filter(F.from_user.id == config.ADMIN_ID)          # все хендлеры ниже — только для админа
router.callback_query.filter(F.from_user.id == config.ADMIN_ID)


class AdminUpload(StatesGroup):
    waiting_for_data = State()


class AdminDelete(StatesGroup):
    waiting_for_phone = State()


# ── общее ────────────────────────────────────────────────────────────
@router.message(Command("cancel"))
async def cancel_cmd(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Отменено.")


# ── остатки ──────────────────────────────────────────────────────────
@router.message(Command("stock"))
async def stock_cmd(message: Message):
    counts = await db.get_available_counts()
    # PRICES + всё, что есть в базе (так видно опечатки в названии страны)
    countries = list(dict.fromkeys(list(config.PRICES) + list(counts)))
    lines = [f"{c} — {counts.get(c, 0)} шт." for c in countries]
    sold = await db.get_sold_count()
    await message.answer(
        "📦 <b>Остатки:</b>\n" + "\n".join(lines) +
        f"\n\n<b>Всего в наличии:</b> {sum(counts.values())} шт.\n<b>Продано:</b> {sold} шт."
    )


# ── добавление аккаунта ──────────────────────────────────────────────
@router.message(F.document)
async def handle_docs(message: Message, state: FSMContext):
    if await state.get_state() == Design.waiting_banner.state:
        await message.answer("Отправь картинку как фото (со сжатием), а не файлом.")
        return
    name = message.document.file_name or ""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ("session", "json"):
        await message.answer("❌ Поддерживаются только форматы .session и .json")
        return

    data = await state.get_data()
    files = {f["ext"]: f for f in data.get("files", [])}      # один файл на расширение
    files[ext] = {"id": message.document.file_id, "name": name, "ext": ext}
    await state.update_data(files=list(files.values()))

    if len(files) == 2:
        await state.set_state(AdminUpload.waiting_for_data)
        await message.answer(
            "✅ 2 файла получены.\n"
            "Напиши страну, номер без плюса и 2FA пароль через пробел.\n"
            "Пример: США 16673742498 Нет\n"
            "(отмена: /cancel)"
        )
    else:
        need = "json" if ext == "session" else "session"
        await message.answer(f"Получен .{ext}, жду ещё .{need}")


@router.message(AdminUpload.waiting_for_data, F.text, ~F.text.startswith("/"))
async def process_account_data(message: Message, state: FSMContext):
    parts = message.text.split()
    if len(parts) < 3:
        await message.answer(
            "❌ Ошибка формата. Нужно: Страна Номер Пароль.\n"
            "Если пароля нет, напишите 'Нет'."
        )
        return

    canon = {c.lower(): c for c in config.PRICES}
    country = canon.get(parts[0].lower())
    if not country:
        await message.answer("❌ Неизвестная страна. Доступны: " + ", ".join(config.PRICES))
        return

    phone = parts[1].lstrip("+")
    password = " ".join(parts[2:])

    if not phone.isdigit():
        await message.answer("❌ Номер телефона должен состоять только из цифр.")
        return
    if await db.account_exists(phone):
        await message.answer(f"❌ Аккаунт {phone} уже есть в базе. Сначала удали его: /del {phone}")
        return

    data = await state.get_data()
    files = data.get("files", [])
    os.makedirs("sessions", exist_ok=True)

    # Скачиваем файлы и переименовываем в номер телефона
    saved = []
    try:
        for f in files:
            path = f"sessions/{phone}.{f['ext']}"
            await message.bot.download(f["id"], destination=path)
            saved.append(path)
    except Exception as ex:
        for p in saved:
            if os.path.exists(p):
                os.remove(p)
        await message.answer(f"❌ Не удалось скачать файлы: {ex}\nОтправь файлы заново.")
        await state.clear()
        return

    await db.add_account(country, phone, password)
    left = (await db.get_available_counts()).get(country, 0)
    await message.answer(f"✅ Аккаунт <b>{phone}</b> ({country}) добавлен на витрину!\n📦 {country}: {left} шт.")
    await state.clear()


# ── удаление аккаунта ────────────────────────────────────────────────
async def _delete(message: Message, raw: str):
    phone = raw.strip().lstrip("+")
    if not phone.isdigit():
        await message.answer("❌ Нужен номер, только цифры.")
        return
    if await db.delete_account(phone):
        for ext in ("session", "json"):
            p = f"sessions/{phone}.{ext}"
            if os.path.exists(p):
                os.remove(p)
        await message.answer(f"✅ Аккаунт <b>{phone}</b> удален с витрины и сервера!")
    else:
        await message.answer(f"❌ Аккаунт с номером {phone} не найден в базе.")


@router.message(Command("del"))
async def start_delete(message: Message, command: CommandObject, state: FSMContext):
    if command.args:                       # /del 16673742498
        await state.clear()
        await _delete(message, command.args)
        return
    await message.answer("🗑 Отправь номер телефона аккаунта, который хочешь удалить (только цифры):")
    await state.set_state(AdminDelete.waiting_for_phone)


@router.message(AdminDelete.waiting_for_phone, F.text, ~F.text.startswith("/"))
async def process_delete(message: Message, state: FSMContext):
    await _delete(message, message.text)
    await state.clear()



# ── /design: оформление прямо из Telegram ────────────────────────────
class Design(StatesGroup):
    waiting_emoji = State()
    waiting_text = State()
    waiting_sticker = State()
    waiting_banner = State()
    waiting_link = State()


NOT_COMMAND = F.func(lambda m: not (m.text or "").startswith("/"))


async def _edit(callback: CallbackQuery, text: str, kb=None):
    """Панель /design — всегда обычный текст, без баннера."""
    await ui.edit(callback, text, kb, banner_on=False)


def _ib(text: str, cb: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=cb)


def _markup(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows])


def _home_text() -> str:
    n_em = sum(1 for k in ui.EMOJI if ui.setting(f"emoji:{k}"))
    n_tx = sum(1 for k in texts.LABELS if ui.setting(f"text:{k}"))
    return (
        "🎨 <b>Оформление</b>\n\n"
        f"Анимированные эмодзи: <b>{'ВКЛ' if ui.premium_on() else 'ВЫКЛ'}</b>\n"
        f"Своих эмодзи задано: {n_em} из {len(ui.EMOJI)}\n"
        f"Своих текстов: {n_tx} из {len(texts.LABELS)}\n"
        f"Стикер приветствия: {'есть' if ui.welcome_sticker() else 'нет'}\n"
        f"Баннер (фото): {'есть' if ui.banner() else 'нет'}\n"
        f"Ссылок задано: {sum(1 for k in ui.LINK_NAMES if ui.link(k))} из {len(ui.LINK_NAMES)}\n\n"
        "<i>Анимированные эмодзи работают, только если у владельца бота есть Telegram Premium.</i>"
    )


def _home_kb() -> InlineKeyboardMarkup:
    return _markup(
        [_ib("✨ Анимация: " + ("выключить" if ui.premium_on() else "включить"), "adm_prem")],
        [_ib("🎨 Эмодзи (кнопки, заголовки)", "adm_emlist")],
        [_ib("📝 Тексты (приветствие, о нас…)", "adm_txlist")],
        [_ib("🔗 Ссылки (канал, соцсети)", "adm_ln")],
        [_ib("🖼 Баннер (фото)", "adm_bn")],
        [_ib("🎬 Стикер приветствия", "adm_stk")],
    )


async def _test_emoji(bot, chat_id: int, emoji_id: str) -> bool:
    """Проверяем, что Telegram принимает от бота премиум-эмодзи (в тексте и на кнопке)."""
    try:
        m = await bot.send_message(
            chat_id, f'<tg-emoji emoji-id="{emoji_id}">🔹</tg-emoji> проверка',
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
                text="проверка", callback_data="adm_home", icon_custom_emoji_id=emoji_id)]]))
        await m.delete()
        return True
    except TelegramBadRequest:
        return False


@router.message(Command("design", "emoji"))
async def design_cmd(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(_home_text(), reply_markup=_home_kb())


@router.callback_query(F.data == "adm_home")
async def adm_home(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await _edit(callback, _home_text(), _home_kb())


@router.callback_query(F.data == "adm_prem")
async def adm_prem(callback: CallbackQuery, state: FSMContext):
    if ui.premium_on():
        await ui.set_setting("premium", "0")
    else:
        eid = next((ui.setting(f"emoji:{k}") for k in ui.EMOJI if ui.setting(f"emoji:{k}")), None)
        if not eid:
            await callback.answer("Сначала задай хотя бы одно эмодзи в разделе «Эмодзи».", show_alert=True)
            return
        if not await _test_emoji(callback.bot, callback.from_user.id, eid):
            await callback.answer(
                "Telegram не принял премиум-эмодзи от бота. Нужен Telegram Premium у владельца бота.",
                show_alert=True)
            return
        await ui.set_setting("premium", "1")
    await _edit(callback, _home_text(), _home_kb())


# ---- эмодзи ----
@router.callback_query(F.data == "adm_emlist")
async def adm_emlist(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    rows, row = [], []
    for key, (fallback, _) in ui.EMOJI.items():
        mark = "✅" if ui.setting(f"emoji:{key}") else fallback
        row.append(_ib(f"{mark} {ui.SLOT_LABELS.get(key, key)}", f"adm_em:{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([_ib("⬅️ Назад", "adm_home")])
    await _edit(
        callback,
        "🎨 <b>Где поменять эмодзи?</b>\n✅ — своё уже задано.",
        InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("adm_em:"))
async def adm_em(callback: CallbackQuery, state: FSMContext):
    key = callback.data.removeprefix("adm_em:")
    if key not in ui.EMOJI:
        await callback.answer("Такого места нет.", show_alert=True)
        return
    await state.set_state(Design.waiting_emoji)
    await state.update_data(slot=key)
    await _edit(
        callback,
        f"Место: <b>{html.escape(ui.SLOT_LABELS.get(key, key))}</b>\n"
        f"Сейчас: {ui.EMOJI[key][0]}{' (своё задано)' if ui.setting(f'emoji:{key}') else ''}\n\n"
        "Отправь сообщением <b>одно премиум-эмодзи</b> — выбери его в панели эмодзи с анимацией, "
        "как в обычном сообщении. Отмена: /cancel",
        _markup([_ib("♻️ Сбросить на обычное", f"adm_emreset:{key}")], [_ib("⬅️ Назад", "adm_emlist")])
    )


@router.callback_query(F.data.startswith("adm_emreset:"))
async def adm_emreset(callback: CallbackQuery, state: FSMContext):
    await ui.delete_setting("emoji:" + callback.data.removeprefix("adm_emreset:"))
    await adm_emlist(callback, state)


@router.message(Design.waiting_emoji, F.entities.func(lambda ents: bool(ents) and any(x.type == "custom_emoji" for x in ents)))
async def got_emoji(message: Message, state: FSMContext):
    key = (await state.get_data()).get("slot")
    if key not in ui.EMOJI:
        await state.clear()
        return
    eid = next(x.custom_emoji_id for x in message.entities if x.type == "custom_emoji")
    await ui.set_setting(f"emoji:{key}", eid)
    await state.clear()

    kb = _markup([_ib("🎨 Ещё эмодзи", "adm_emlist")], [_ib("⬅️ В оформление", "adm_home")])
    label = html.escape(ui.SLOT_LABELS.get(key, key))
    try:
        await message.answer(f'<tg-emoji emoji-id="{eid}">{ui.EMOJI[key][0]}</tg-emoji> ✅ Сохранено: <b>{label}</b>', reply_markup=kb)
    except TelegramBadRequest:
        await message.answer(
            "⚠️ Сохранил, но Telegram не принял это эмодзи от бота (нужен Premium у владельца бота). "
            "Включать анимацию не стоит.", reply_markup=kb)
    if not ui.premium_on():
        await message.answer("Анимация сейчас выключена. Включи её в /design, чтобы эмодзи появились в боте.")


@router.message(Design.waiting_emoji, NOT_COMMAND)
async def not_emoji(message: Message):
    await message.answer("Не вижу премиум-эмодзи. Отправь именно анимированное эмодзи из панели Premium. Отмена: /cancel")


# ---- тексты ----
@router.callback_query(F.data == "adm_txlist")
async def adm_txlist(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    rows = [[_ib(("✅ " if ui.setting(f"text:{k}") else "") + label, f"adm_tx:{k}")] for k, label in texts.LABELS.items()]
    rows.append([_ib("⬅️ Назад", "adm_home")])
    await _edit(
        callback,
        "📝 <b>Какой текст поменять?</b>\n✅ — уже свой, не стандартный.",
        InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("adm_tx:"))
async def adm_tx(callback: CallbackQuery, state: FSMContext):
    name = callback.data.removeprefix("adm_tx:")
    if name not in texts.LABELS:
        await callback.answer("Такого текста нет.", show_alert=True)
        return
    await state.set_state(Design.waiting_text)
    await state.update_data(text_name=name)
    await _edit(
        callback,
        f"📝 <b>{texts.LABELS[name]}</b>\n\n"
        "Отправь сообщением новый текст. Пиши как обычное сообщение: жирный, цитаты, премиум-эмодзи "
        "в любом месте — всё сохранится. Текущий текст пришлю следующим сообщением. Отмена: /cancel",
        _markup([_ib("♻️ Вернуть стандартный", f"adm_txreset:{name}")], [_ib("⬅️ Назад", "adm_txlist")])
    )
    try:
        await callback.message.answer(texts.get(name))
    except TelegramBadRequest:
        pass


@router.callback_query(F.data.startswith("adm_txreset:"))
async def adm_txreset(callback: CallbackQuery, state: FSMContext):
    await ui.delete_setting("text:" + callback.data.removeprefix("adm_txreset:"))
    await adm_txlist(callback, state)


@router.message(Design.waiting_text, F.text, NOT_COMMAND)
async def got_text(message: Message, state: FSMContext):
    name = (await state.get_data()).get("text_name")
    if name not in texts.LABELS:
        await state.clear()
        return
    new_text = message.html_text            # форматирование и премиум-эмодзи → HTML
    if len(new_text) > 3500:
        await message.answer("❌ Слишком длинно (максимум ~3500 символов). Сократи и отправь снова.")
        return
    try:
        await message.answer(new_text)       # предпросмотр + проверка, что Telegram принимает текст
    except TelegramBadRequest as ex:
        await message.answer(f"❌ Telegram не принял текст: {html.escape(str(ex))}\nПопробуй без премиум-эмодзи или /cancel")
        return
    await ui.set_setting(f"text:{name}", new_text)
    await state.clear()
    await message.answer(
        f"✅ Сохранено: <b>{texts.LABELS[name]}</b>. Проверь в боте: /start",
        reply_markup=_markup([_ib("📝 Другие тексты", "adm_txlist")], [_ib("⬅️ В оформление", "adm_home")])
    )


# ---- ссылки: канал и соцсети ----
@router.callback_query(F.data == "adm_ln")
async def adm_ln(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    rows = [[_ib(("✅ " if ui.link(k) else "➕ ") + title, f"adm_lk:{k}")] for k, title in ui.LINK_NAMES.items()]
    rows.append([_ib("⬅️ Назад", "adm_home")])
    await _edit(
        callback,
        "🔗 <b>Ссылки</b>\n✅ — задана, ➕ — пока нет.\n"
        "Кнопка в меню появляется, только когда ссылка задана.",
        InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("adm_lk:"))
async def adm_lk(callback: CallbackQuery, state: FSMContext):
    name = callback.data.removeprefix("adm_lk:")
    if name not in ui.LINK_NAMES:
        await callback.answer("Такой ссылки нет.", show_alert=True)
        return
    await state.set_state(Design.waiting_link)
    await state.update_data(link_name=name)
    cur = ui.link(name)
    hint = "ссылку (https://…) или @username" if name == "channel" else "ссылку (https://…)"
    await _edit(
        callback,
        f"🔗 <b>{ui.LINK_NAMES[name]}</b>\nСейчас: {'<code>' + html.escape(cur) + '</code>' if cur else 'не задана'}\n\n"
        f"Отправь {hint}. Отмена: /cancel",
        _markup([_ib("🗑 Убрать ссылку", f"adm_lkoff:{name}")], [_ib("⬅️ Назад", "adm_ln")])
    )


@router.callback_query(F.data.startswith("adm_lkoff:"))
async def adm_lkoff(callback: CallbackQuery, state: FSMContext):
    name = callback.data.removeprefix("adm_lkoff:")
    if name in ui.LINK_NAMES:
        await ui.set_setting(f"link:{name}", "")     # "" = ссылки нет (перекрывает .env)
    await adm_ln(callback, state)


@router.message(Design.waiting_link, F.text, NOT_COMMAND)
async def got_link(message: Message, state: FSMContext):
    name = (await state.get_data()).get("link_name")
    if name not in ui.LINK_NAMES:
        await state.clear()
        return
    url = ui.normalize_link(message.text, allow_at=(name == "channel"))
    if not url:
        await message.answer("❌ Нужна ссылка вида https://… (для канала можно @username). Попробуй ещё раз или /cancel")
        return
    await ui.set_setting(f"link:{name}", url)
    await state.clear()
    await message.answer(
        f"✅ Сохранено: <b>{ui.LINK_NAMES[name]}</b>\n<code>{html.escape(url)}</code>\nКнопка уже в меню: /start",
        reply_markup=_markup([_ib("🔗 Другие ссылки", "adm_ln")], [_ib("⬅️ В оформление", "adm_home")])
    )


@router.message(Design.waiting_link, NOT_COMMAND)
async def not_link(message: Message):
    await message.answer("Отправь ссылку текстом. Или /cancel")


# ---- баннер (фото сверху на всех экранах) ----
@router.callback_query(F.data == "adm_bn")
async def adm_bn(callback: CallbackQuery, state: FSMContext):
    await state.set_state(Design.waiting_banner)
    await _edit(
        callback,
        f"🖼 <b>Баннер</b>\nСейчас: {'есть' if ui.banner() else 'нет'}\n\n"
        "Отправь <b>фото</b> (обычным способом, не файлом). Оно появится над текстом на всех экранах бота: "
        "приветствие, каталог, кабинет, покупки, о нас. Лучше горизонтальное, примерно 1280×720. Отмена: /cancel",
        _markup([_ib("🗑 Убрать баннер", "adm_bnoff")], [_ib("⬅️ Назад", "adm_home")])
    )


@router.callback_query(F.data == "adm_bnoff")
async def adm_bnoff(callback: CallbackQuery, state: FSMContext):
    await ui.set_setting("banner", "")
    await state.clear()
    await _edit(callback, _home_text(), _home_kb())


@router.message(Design.waiting_banner, F.photo)
async def got_banner(message: Message, state: FSMContext):
    file_id = message.photo[-1].file_id      # самое большое разрешение
    await ui.set_setting("banner", file_id)
    await state.clear()
    await message.answer("✅ Баннер сохранён. Проверь: /start",
                         reply_markup=_markup([_ib("⬅️ В оформление", "adm_home")]))


@router.message(Design.waiting_banner, NOT_COMMAND)
async def not_banner(message: Message):
    await message.answer("Нужно фото, отправленное обычным способом (не файлом). Или /cancel")


# ---- стикер приветствия ----
@router.callback_query(F.data == "adm_stk")
async def adm_stk(callback: CallbackQuery, state: FSMContext):
    await state.set_state(Design.waiting_sticker)
    await _edit(
        callback,
        f"🎬 <b>Стикер приветствия</b>\nСейчас: {'есть' if ui.welcome_sticker() else 'нет'}\n\n"
        "Отправь анимированный стикер — бот будет слать его перед меню при /start. Отмена: /cancel",
        _markup([_ib("🗑 Убрать стикер", "adm_stkoff")], [_ib("⬅️ Назад", "adm_home")])
    )


@router.callback_query(F.data == "adm_stkoff")
async def adm_stkoff(callback: CallbackQuery, state: FSMContext):
    await ui.set_setting("sticker", "")     # "" = без стикера (перекрывает .env)
    await state.clear()
    await _edit(callback, _home_text(), _home_kb())


@router.message(Design.waiting_sticker, F.sticker)
async def got_sticker(message: Message, state: FSMContext):
    await ui.set_setting("sticker", message.sticker.file_id)
    await state.clear()
    await message.answer_sticker(message.sticker.file_id)
    await message.answer("✅ Стикер приветствия сохранён. Проверь: /start",
                         reply_markup=_markup([_ib("⬅️ В оформление", "adm_home")]))


@router.message(Design.waiting_sticker, NOT_COMMAND)
async def not_sticker(message: Message):
    await message.answer("Нужен именно стикер. Отправь его или /cancel")


# ── помощники для оформления: достаём ID стикера / премиум-эмодзи ───
@router.message(F.sticker)
async def sticker_id(message: Message):
    s = message.sticker
    text = f"file_id (для WELCOME_STICKER):\n<code>{s.file_id}</code>"
    if s.custom_emoji_id:
        text += f"\n\ncustom_emoji_id:\n<code>{s.custom_emoji_id}</code>"
    await message.answer(text)


def _has_custom_emoji(ents) -> bool:
    return bool(ents) and any(e.type == "custom_emoji" for e in ents)


@router.message(F.entities.func(_has_custom_emoji))
async def emoji_ids(message: Message):
    ids = [e.custom_emoji_id for e in message.entities if e.type == "custom_emoji"]
    await message.answer("custom_emoji_id:\n" + "\n".join(f"<code>{i}</code>" for i in ids))
