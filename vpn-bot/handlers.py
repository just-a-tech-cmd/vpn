import html
import logging
import time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, Message, PreCheckoutQuery
)

import config
import database as db
import keyboards as kb
import marzban
import payments
import texts
import ui
from config import CHANNEL_ID, PLANS, TRIAL_DAYS
from notify import notify_admins, user_tag
from ui import btn, e

router = Router()


def _name(user) -> str:
    return user.first_name or "друг"


async def _trial_available(user_id: int) -> bool:
    """Пробный период показываем, пока он не использован и нет активной подписки."""
    user = await db.get_user(user_id)
    return not (user and (user["trial_used"] or user["expires_at"] > time.time()))


async def _main_kb(user_id: int) -> InlineKeyboardMarkup:
    return kb.main_menu(await _trial_available(user_id))


# ── Команды ──────────────────────────────────────────────────────────
@router.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    await db.create_user(uid, marzban.username_for(uid))
    await ui.send_sticker(message.bot, message.chat.id, "start")
    await ui.send_screen(message, texts.get("start", _name(message.from_user)), await _main_kb(uid))


@router.message(Command("help"))
async def help_command(message: Message):
    await message.answer(
        "🆘 <b>Помощь</b>\n\n"
        "/start — главное меню\n"
        "/currency — способы оплаты\n"
        "/legal — юридическая информация\n\n"
        "Если возник вопрос или нужна помощь — напишите нам напрямую:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            btn(f"Написать {config.SUPPORT_USERNAME}", "help", url=kb.support_url(), style="primary")
        ]]),
    )


@router.message(Command("legal"))
async def legal_command(message: Message):
    await message.answer(texts.get("legal"))


@router.message(Command("currency"))
async def currency_command(message: Message):
    await message.answer(texts.get("payments"))


# ── Меню и информационные экраны ─────────────────────────────────────
@router.callback_query(F.data == "back_main")
async def back_main(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await ui.edit(call, texts.get("start", _name(call.from_user)), await _main_kb(call.from_user.id))


@router.callback_query(F.data == "about")
async def about(call: CallbackQuery):
    await ui.edit(call, texts.get("about"), kb.back_kb())


@router.callback_query(F.data == "privileges")
async def privileges(call: CallbackQuery):
    await ui.edit(call, texts.get("privileges"), kb.privileges_kb())


@router.callback_query(F.data == "socials")
async def socials(call: CallbackQuery):
    if not any(ui.link(key) for key, _, _ in kb.SOCIALS):
        await call.answer("Ссылки пока не добавлены.", show_alert=True)
        return
    await ui.edit(
        call,
        f"{e('socials')} <b>Наши соцсети</b>\n\nПодписывайтесь, чтобы быть в курсе новостей:",
        kb.socials_kb()
    )


@router.callback_query(F.data == "instructions")
async def instructions(call: CallbackQuery):
    await ui.edit(call, texts.get("instructions"), kb.instructions_menu())


@router.callback_query(F.data.startswith("instr_"))
async def instruction_platform(call: CallbackQuery):
    platform = call.data.removeprefix("instr_")
    if platform not in ("ios", "android", "windows", "macos"):
        await call.answer()
        return
    await ui.edit(call, texts.get(platform), kb.instr_back_kb())


# ── Тарифы и оплата ──────────────────────────────────────────────────
@router.callback_query(F.data == "plans")
async def plans(call: CallbackQuery):
    await ui.edit(call, texts.plans_text(), kb.plans_menu())


@router.callback_query(F.data.startswith("buy_"))
async def buy(call: CallbackQuery):
    plan = PLANS.get(call.data.removeprefix("buy_"))
    if not plan:
        await call.answer("Тариф недоступен.", show_alert=True)
        return
    stars = payments.stars_for(plan["price"])
    await ui.edit(
        call,
        f"{e('plans')} <b>Тариф: {plan['title']}</b> — {plan['price']}₽\n\n"
        "Выберите способ оплаты:\n"
        "• <b>СБП</b> — через приложение вашего банка\n"
        f"• <b>Telegram Stars</b> — {stars} ⭐ (курс: 1 ⭐ = {config.STARS_RUB_RATE:g} ₽)",
        kb.pay_methods_kb(call.data.removeprefix("buy_"), stars),
    )


@router.callback_query(F.data.startswith("paysbp_"))
async def pay_sbp(call: CallbackQuery, bot: Bot):
    plan_key = call.data.removeprefix("paysbp_")
    plan = PLANS.get(plan_key)
    if not plan:
        await call.answer("Тариф недоступен.", show_alert=True)
        return
    await call.answer("Создаём счёт…")
    try:
        me = await bot.me()
        payment_id, url = await payments.create_sbp_payment(
            plan["price"], f"Подписка: {plan['title']}", me.username, call.from_user.id)
    except Exception:
        logging.exception("yookassa create failed")
        await call.message.answer("⚠️ Не удалось создать счёт. Попробуйте позже или напишите в поддержку.")
        return
    await db.create_payment(payment_id, call.from_user.id, plan_key, plan["price"])
    await ui.edit(
        call,
        f"{e('sbp')} <b>Счёт на оплату</b>\n\n"
        f"Тариф: {plan['title']} — {plan['price']}₽ (СБП)\n\n"
        "Нажмите «Оплатить». Подписка активируется автоматически (обычно в течение минуты), "
        "кнопка «Я оплатил» — для ручной проверки.",
        kb.pay_check_kb(payment_id, url), answer=False,
    )


@router.callback_query(F.data.startswith("paystars_"))
async def pay_stars(call: CallbackQuery):
    plan_key = call.data.removeprefix("paystars_")
    plan = PLANS.get(plan_key)
    if not plan:
        await call.answer("Тариф недоступен.", show_alert=True)
        return
    stars = payments.stars_for(plan["price"])
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Оплатить {stars} ⭐", pay=True)],     # кнопка оплаты должна быть первой
        [btn("К тарифам", "back", cb="plans")],
    ])
    try:
        await call.message.answer_invoice(
            title=f"SUSLIK_VPN — {plan['title']}",
            description=f"Подписка на VPN: {plan['title']} ({plan['price']} ₽)",
            payload=f"plan:{plan_key}",
            currency="XTR",
            prices=[LabeledPrice(label=plan["title"], amount=stars)],
            provider_token="",           # для звёзд пустой
            reply_markup=markup,
        )
    except TelegramBadRequest:
        logging.exception("stars invoice failed")
        await call.answer("Не удалось создать счёт в звёздах. Оплатите через СБП.", show_alert=True)
        return
    await call.answer()
    try:
        await call.message.delete()      # убираем выбор способа, остаётся счёт
    except TelegramBadRequest:
        pass


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    payload = query.invoice_payload or ""
    ok = query.currency == "XTR" and payload.startswith("plan:") and payload.removeprefix("plan:") in PLANS
    await query.answer(ok=ok, error_message=None if ok else "Счёт недействителен. Создайте новый в боте.")


@router.message(F.successful_payment)
async def stars_paid(message: Message, bot: Bot):
    sp = message.successful_payment
    uid = message.from_user.id
    payload = sp.invoice_payload or ""
    plan_key = payload.removeprefix("plan:") if payload.startswith("plan:") else ""
    plan = PLANS.get(plan_key)

    if sp.currency != "XTR" or plan is None:    # деньги списаны, а понять тариф не можем — сообщаем админам
        await notify_admins(
            bot,
            f"⚠️ <b>Платёж звёздами не распознан</b>\n👤 {await user_tag(bot, uid)}\n"
            f"{sp.total_amount} {sp.currency}, payload: <code>{html.escape(payload)}</code>\n"
            f"charge_id: <code>{html.escape(sp.telegram_payment_charge_id)}</code>")
        await message.answer("⚠️ Оплата получена, но выдать ключ автоматически не удалось. Напишите в поддержку — всё решим.")
        return

    payment_id = f"stars:{sp.telegram_payment_charge_id}"
    await db.create_user(uid, marzban.username_for(uid))
    if not await db.record_paid(payment_id, uid, plan_key, plan["price"]):
        return    # этот платёж уже обработан
    status, _ = await payments.activate_paid(bot, payment_id, notify_user=True)
    if status == "activation_failed":
        await message.answer(
            "⚠️ Оплата получена, но ключ пока не выдан — сервис временно недоступен. "
            "Мы уже знаем и выдадим подписку автоматически, как только он заработает. "
            "Если задержка затянется — напишите в поддержку.")


@router.callback_query(F.data.startswith("check_"))
async def check_payment(call: CallbackQuery, bot: Bot):
    payment_id = call.data.removeprefix("check_")
    row = await db.get_payment(payment_id)
    if row is None or row["tg_id"] != call.from_user.id:
        await call.answer("Платёж не найден.", show_alert=True)
        return

    status, data = await payments.process_payment(bot, payment_id, notify_user=False)
    if status == "activated":
        await ui.send_sticker(bot, call.from_user.id, "paid")
        await ui.edit(call, texts.paid_text(data["new_expire"], data["link"]), kb.after_pay_kb())
    elif status == "already":
        await call.answer("Уже активировано ✅", show_alert=True)
    elif status == "pending":
        await call.answer("Оплата ещё не поступила. Попробуйте через минуту.", show_alert=True)
    elif status == "canceled":
        await call.answer("Платёж отменён или истёк. Создайте новый счёт.", show_alert=True)
    elif status == "activation_failed":
        await call.answer("Оплата получена, но ключ пока не выдан. Мы уже знаем и всё решим.", show_alert=True)
    else:
        await call.answer("Не удалось проверить платёж. Попробуйте чуть позже.", show_alert=True)


# ── Пробный период ───────────────────────────────────────────────────
@router.callback_query(F.data == "trial")
async def trial(call: CallbackQuery, bot: Bot):
    uid = call.from_user.id
    user = await db.get_user(uid)
    if user and user["trial_used"]:
        await call.answer("Пробный период уже был использован.", show_alert=True)
        return
    if user and user["expires_at"] > time.time():
        await call.answer("У вас уже есть активная подписка — пробный период не нужен.", show_alert=True)
        return

    # подписка на канал (если канал настроен)
    if CHANNEL_ID:
        try:
            member = await bot.get_chat_member(CHANNEL_ID, uid)
            subscribed = member.status in ("member", "administrator", "creator")
        except Exception as ex:
            logging.warning("get_chat_member failed: %s", ex)
            subscribed = False
        if not subscribed:
            await ui.edit(
                call,
                f"{e('trial')} <b>Пробный период — {texts.days_word(TRIAL_DAYS)}</b>\n\n"
                "Чтобы получить его бесплатно, подпишитесь на наш канал, "
                "затем нажмите «Проверить подписку».",
                kb.trial_subscribe_kb(),
            )
            return

    if not await db.claim_trial(uid):      # защита от двойного нажатия
        await call.answer("Пробный период уже был использован.", show_alert=True)
        return
    username = marzban.username_for(uid)
    try:
        new_expire = await marzban.extend_user(username, TRIAL_DAYS)
    except Exception:
        logging.exception("trial activation failed")
        await db.release_trial(uid)
        await notify_admins(bot, f"🚨 <b>Не удалось выдать пробный период</b>\n👤 {await user_tag(bot, uid)}\nПроверь Marzban.")
        await call.answer("Сервис временно недоступен. Попробуйте через несколько минут.", show_alert=True)
        return

    await db.set_expires(uid, new_expire)
    link = await marzban.get_subscription_link(username)
    await notify_admins(
        bot, f"🎁 <b>Выдан пробный период</b>\n👤 {await user_tag(bot, uid)}\nСрок: {texts.days_word(TRIAL_DAYS)}")
    await ui.send_sticker(bot, uid, "trial")
    await ui.edit(call, texts.trial_text(link), kb.after_pay_kb())


# ── Ключи ────────────────────────────────────────────────────────────
@router.callback_query(F.data == "mykeys")
async def mykeys(call: CallbackQuery):
    uid = call.from_user.id
    user = await db.get_user(uid)
    if not user or user["expires_at"] == 0:
        await ui.edit(
            call,
            f"{e('keys')} <b>Мои ключи</b>\n\nУ вас пока нет активной подписки. "
            "Выберите тариф или получите пробный период.",
            kb.no_sub_kb(await _trial_available(uid)),
        )
        return
    link = await marzban.get_subscription_link(marzban.username_for(uid))
    await ui.edit(call, texts.mykeys_text(user["expires_at"], link), kb.mykeys_kb())


@router.callback_query(F.data == "reissue")
async def reissue(call: CallbackQuery):
    user = await db.get_user(call.from_user.id)
    if not user or user["expires_at"] == 0:
        await call.answer("У вас пока нет подписки.", show_alert=True)
        return
    await ui.edit(
        call,
        f"{e('reissue')} <b>Перевыпустить ключ?</b>\n\n"
        "Старая ссылка и все подключённые по ней устройства перестанут работать — "
        "новый ключ нужно будет вставить в приложение заново. Срок подписки не изменится.",
        kb.reissue_confirm_kb(),
    )


@router.callback_query(F.data == "reissue_yes")
async def reissue_yes(call: CallbackQuery):
    username = marzban.username_for(call.from_user.id)
    try:
        link = await marzban.reissue_key(username)
    except Exception:
        logging.exception("reissue failed")
        await call.answer("Не удалось перевыпустить ключ. Попробуйте позже.", show_alert=True)
        return
    await ui.edit(
        call,
        f"{e('reissue')} <b>Ключ перевыпущен.</b> Старая ссылка больше не работает.\n\n{texts.key_block(link)}",
        kb.mykeys_kb(),
    )


@router.callback_query(F.data == "history")
async def history(call: CallbackQuery):
    rows = await db.get_user_payments(call.from_user.id, 5)
    if not rows:
        body = "Пока нет оплаченных периодов."
    else:
        lines = []
        for r in rows:
            plan = PLANS.get(r["plan_key"])
            title = plan["title"] if plan else r["plan_key"]
            via = "⭐" if str(r["id"]).startswith("stars:") else "СБП"
            lines.append(f"• {ui.fmt_date(r['created_at'])} — {title} — {r['amount']:.0f} ₽ ({via})")
        body = "\n".join(lines)
    await ui.edit(call, f"{e('history')} <b>История платежей</b>\n\n{body}", kb.back_kb("mykeys"))
