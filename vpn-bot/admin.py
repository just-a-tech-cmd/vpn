import html
import logging
import time

from aiogram import F, Bot, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
import database as db
import marzban
import texts
import ui

router = Router()
_ADMINS = set(config.ADMIN_IDS)
router.message.filter(F.from_user.id.in_(_ADMINS))          # все хендлеры ниже — только для админов
router.callback_query.filter(F.from_user.id.in_(_ADMINS))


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


# ── Общее ────────────────────────────────────────────────────────────
@router.message(Command("cancel"))
async def cancel_cmd(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Отменено.")


@router.message(Command("stats"))
async def stats_cmd(message: Message):
    s = await db.get_stats(int(time.time()))
    text = (
        "📊 <b>Статистика</b>\n\n"
        f"👥 Пользователей: <b>{s['users']}</b>\n"
        f"🟢 Активных подписок: <b>{s['active']}</b>\n"
        f"🎁 Взяли пробный период: {s['trials']}\n\n"
        f"💰 Оплат: <b>{s['paid_count']}</b> на <b>{s['paid_sum']:.0f} ₽</b>\n"
        f"📅 За 30 дней: <b>{s['paid_sum_30d']:.0f} ₽</b>"
    )
    if s["stuck"]:
        text += f"\n\n⚠️ Оплачено, но подписка не выдана: <b>{s['stuck']}</b> (бот повторяет попытки, проверь Marzban)"
    await message.answer(text)


@router.message(Command("grant"))
async def grant_access(message: Message, command: CommandObject, bot: Bot):
    parts = (command.args or "").split()
    if len(parts) != 2:
        await message.answer("Использование: /grant &lt;tg_id&gt; &lt;дней&gt;\nПример: /grant 123456789 30")
        return
    try:
        target_id, days = int(parts[0]), int(parts[1])
    except ValueError:
        await message.answer("tg_id и дни должны быть числами.")
        return
    if not (1 <= days <= 3650):
        await message.answer("Дни — от 1 до 3650.")
        return

    username = marzban.username_for(target_id)
    await db.create_user(target_id, username)
    try:
        new_expire = await marzban.extend_user(username, days)
    except Exception as ex:
        logging.exception("grant failed")
        await message.answer(f"❌ Marzban вернул ошибку:\n<code>{html.escape(str(ex))[:500]}</code>")
        return
    await db.set_expires(target_id, new_expire)
    link = await marzban.get_subscription_link(username)

    await message.answer(
        f"✅ Доступ выдан\nПользователь: <code>{target_id}</code>\nДо: {ui.fmt_date(new_expire)}\n\n"
        f"{texts.key_block(link)}"
    )
    try:
        await ui.send_sticker(bot, target_id, "paid")
        await bot.send_message(
            target_id,
            f"🎁 Вам выдан доступ к VPN на {texts.days_word(days)}!\n\n{texts.key_block(link)}\n\n"
            "Инструкцию по подключению смотрите в меню бота: /start")
    except Exception:
        await message.answer("⚠️ Не удалось отправить сообщение пользователю (возможно, он не запускал бота).")


# ── /design: оформление прямо из Telegram ────────────────────────────
def _home_text() -> str:
    n_em = sum(1 for k in ui.EMOJI if ui.setting(f"emoji:{k}"))
    n_tx = sum(1 for k in texts.LABELS if ui.setting(f"text:{k}"))
    n_st = sum(1 for k in ui.STICKER_SLOTS if ui.sticker(k))
    return (
        "🎨 <b>Оформление</b>\n\n"
        f"Анимированные эмодзи: <b>{'ВКЛ' if ui.premium_on() else 'ВЫКЛ'}</b>\n"
        f"Своих эмодзи задано: {n_em} из {len(ui.EMOJI)}\n"
        f"Своих текстов: {n_tx} из {len(texts.LABELS)}\n"
        f"Стикеров задано: {n_st} из {len(ui.STICKER_SLOTS)}\n"
        f"Баннер (фото): {'есть' if ui.banner() else 'нет'}\n"
        f"Ссылок задано: {sum(1 for k in ui.LINK_NAMES if ui.link(k))} из {len(ui.LINK_NAMES)}\n\n"
        "<i>Анимированные эмодзи работают, только если у владельца бота есть Telegram Premium.</i>"
    )


def _home_kb() -> InlineKeyboardMarkup:
    return _markup(
        [_ib("✨ Анимация: " + ("выключить" if ui.premium_on() else "включить"), "adm_prem")],
        [_ib("🎨 Эмодзи (кнопки, заголовки)", "adm_emlist")],
        [_ib("📝 Тексты (приветствие, о нас…)", "adm_txlist")],
        [_ib("🎬 Стикеры", "adm_stk")],
        [_ib("🖼 Баннер (фото)", "adm_bn")],
        [_ib("🔗 Ссылки (канал, соцсети, магазин)", "adm_ln")],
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
    await _edit(callback, "🎨 <b>Где поменять эмодзи?</b>\n✅ — своё уже задано.",
                InlineKeyboardMarkup(inline_keyboard=rows))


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
    await _edit(callback, "📝 <b>Какой текст поменять?</b>\n✅ — уже свой, не стандартный.",
                InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("adm_tx:"))
async def adm_tx(callback: CallbackQuery, state: FSMContext):
    name = callback.data.removeprefix("adm_tx:")
    if name not in texts.LABELS:
        await callback.answer("Такого текста нет.", show_alert=True)
        return
    await state.set_state(Design.waiting_text)
    await state.update_data(text_name=name)
    hint = "\nВ приветствии можно написать <code>{name}</code> — подставится имя пользователя." if name == "start" else ""
    await _edit(
        callback,
        f"📝 <b>{texts.LABELS[name]}</b>\n\n"
        "Отправь сообщением новый текст. Пиши как обычное сообщение: жирный, цитаты, премиум-эмодзи "
        "в любом месте — всё сохранится. Текущий текст пришлю следующим сообщением. "
        f"Для баннера держи текст до ~1000 символов. Отмена: /cancel{hint}",
        _markup([_ib("♻️ Вернуть стандартный", f"adm_txreset:{name}")], [_ib("⬅️ Назад", "adm_txlist")])
    )
    try:
        await callback.message.answer(texts.get(name, first_name="друг"))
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
        await message.answer(new_text.replace("{name}", "друг"))     # предпросмотр + проверка, что Telegram принимает текст
    except TelegramBadRequest as ex:
        await message.answer(f"❌ Telegram не принял текст: {html.escape(str(ex))}\nПопробуй без премиум-эмодзи или /cancel")
        return
    await ui.set_setting(f"text:{name}", new_text)
    await state.clear()
    await message.answer(
        f"✅ Сохранено: <b>{texts.LABELS[name]}</b>. Проверь в боте: /start",
        reply_markup=_markup([_ib("📝 Другие тексты", "adm_txlist")], [_ib("⬅️ В оформление", "adm_home")])
    )


# ---- ссылки: канал, соцсети, магазин ----
@router.callback_query(F.data == "adm_ln")
async def adm_ln(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    rows = [[_ib(("✅ " if ui.link(k) else "➕ ") + title, f"adm_lk:{k}")] for k, title in ui.LINK_NAMES.items()]
    rows.append([_ib("⬅️ Назад", "adm_home")])
    await _edit(
        callback,
        "🔗 <b>Ссылки</b>\n✅ — задана, ➕ — пока нет.\n"
        "Кнопка в меню появляется, только когда ссылка задана. "
        "«Магазин аккаунтов» — ссылка на бота SUSLIK_SHOP.",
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
    hint = "ссылку (https://…) или @username" if name in ("channel", "shop") else "ссылку (https://…)"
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
    url = ui.normalize_link(message.text, allow_at=(name in ("channel", "shop")))
    if not url:
        await message.answer("❌ Нужна ссылка вида https://… (для канала и магазина можно @username). Попробуй ещё раз или /cancel")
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
        "приветствие, тарифы, ключи, инструкции, о нас. Лучше горизонтальное, примерно 1280×720. Отмена: /cancel",
        _markup([_ib("🗑 Убрать баннер", "adm_bnoff")], [_ib("⬅️ Назад", "adm_home")])
    )


@router.callback_query(F.data == "adm_bnoff")
async def adm_bnoff(callback: CallbackQuery, state: FSMContext):
    await ui.set_setting("banner", "")
    await state.clear()
    await _edit(callback, _home_text(), _home_kb())


@router.message(Design.waiting_banner, F.photo)
async def got_banner(message: Message, state: FSMContext):
    await ui.set_setting("banner", message.photo[-1].file_id)      # самое большое разрешение
    await state.clear()
    await message.answer("✅ Баннер сохранён. Проверь: /start",
                         reply_markup=_markup([_ib("⬅️ В оформление", "adm_home")]))


@router.message(Design.waiting_banner, F.document)
async def banner_as_file(message: Message):
    await message.answer("Отправь картинку как фото (со сжатием), а не файлом. Или /cancel")


@router.message(Design.waiting_banner, NOT_COMMAND)
async def not_banner(message: Message):
    await message.answer("Нужно фото, отправленное обычным способом (не файлом). Или /cancel")


# ---- стикеры: разные события ----
@router.callback_query(F.data == "adm_stk")
async def adm_stk(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    rows = [[_ib(("✅ " if ui.sticker(k) else "➕ ") + label, f"adm_sk:{k}")] for k, label in ui.STICKER_SLOTS.items()]
    rows.append([_ib("⬅️ Назад", "adm_home")])
    await _edit(
        callback,
        "🎬 <b>Стикеры</b>\nВыбери событие, при котором бот пришлёт стикер. ✅ — задан, ➕ — пока нет.",
        InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("adm_sk:"))
async def adm_sk(callback: CallbackQuery, state: FSMContext):
    slot = callback.data.removeprefix("adm_sk:")
    if slot not in ui.STICKER_SLOTS:
        await callback.answer("Такого события нет.", show_alert=True)
        return
    await state.set_state(Design.waiting_sticker)
    await state.update_data(sticker_slot=slot)
    await _edit(
        callback,
        f"🎬 <b>{ui.STICKER_SLOTS[slot]}</b>\nСейчас: {'есть' if ui.sticker(slot) else 'нет'}\n\n"
        "Отправь стикер (лучше анимированный) — бот будет присылать его в этот момент. Отмена: /cancel",
        _markup([_ib("🗑 Убрать стикер", f"adm_skoff:{slot}")], [_ib("⬅️ Назад", "adm_stk")])
    )


@router.callback_query(F.data.startswith("adm_skoff:"))
async def adm_skoff(callback: CallbackQuery, state: FSMContext):
    slot = callback.data.removeprefix("adm_skoff:")
    if slot in ui.STICKER_SLOTS:
        await ui.set_setting(f"sticker:{slot}", "")     # "" = без стикера (перекрывает .env)
    await adm_stk(callback, state)


@router.message(Design.waiting_sticker, F.sticker)
async def got_sticker(message: Message, state: FSMContext):
    slot = (await state.get_data()).get("sticker_slot")
    if slot not in ui.STICKER_SLOTS:
        await state.clear()
        return
    await ui.set_setting(f"sticker:{slot}", message.sticker.file_id)
    await state.clear()
    await message.answer_sticker(message.sticker.file_id)
    await message.answer(
        f"✅ Стикер сохранён: <b>{ui.STICKER_SLOTS[slot]}</b>",
        reply_markup=_markup([_ib("🎬 Другие стикеры", "adm_stk")], [_ib("⬅️ В оформление", "adm_home")]))


@router.message(Design.waiting_sticker, NOT_COMMAND)
async def not_sticker(message: Message):
    await message.answer("Нужен именно стикер. Отправь его или /cancel")
