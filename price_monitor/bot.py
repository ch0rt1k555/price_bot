import asyncio
import logging
import re
from html import escape

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from .config import Config
from .db import Database
from .formatting import change_message, history_text, money, product_line
from .parsers import SHOPS, shop_name
from .parsers.base import parse_price_value
from .service import CheckResult, PriceService

log = logging.getLogger("bot")
URL_RE = re.compile(r"https?://\S+")


def err_text(e) -> str:
    """Первая строка ошибки, безопасная для HTML-режима Telegram."""
    first = (str(e).strip().splitlines() or [type(e).__name__])[0]
    return escape(first[:300])

HELP = (
    "👋 Я слежу за ценами на <b>Ozon, Wildberries, DNS и Яндекс Маркете</b>.\n\n"
    "Просто пришлите ссылку на товар — и я начну отслеживать цену.\n\n"
    "<b>Команды</b>\n"
    "/list — мои товары\n"
    "/check <code>id</code> — проверить цену сейчас\n"
    "/checkall — проверить все товары\n"
    "/history <code>id</code> — история цены\n"
    "/target <code>id</code> <code>цена</code> — уведомить, когда цена ≤ заданной (0 — сбросить)\n"
    "/remove <code>id</code> — перестать отслеживать\n"
    "/help — эта справка"
)


def build_router(db: Database, service: PriceService, cfg: Config) -> Router:
    r = Router()

    def item_kb(pid: int) -> InlineKeyboardMarkup:
        kb = InlineKeyboardBuilder()
        kb.button(text="🔄 Проверить", callback_data=f"chk:{pid}")
        kb.button(text="📊 История", callback_data=f"his:{pid}")
        kb.button(text="🗑 Удалить", callback_data=f"del:{pid}")
        kb.adjust(3)
        return kb.as_markup()

    async def _own(message_or_cb, pid_raw: str | None):
        """Возвращает строку товара, принадлежащую пользователю, иначе None."""
        if not pid_raw or not pid_raw.isdigit():
            return None
        return await asyncio.to_thread(db.get_product, int(pid_raw), message_or_cb.from_user.id)

    @r.message(CommandStart())
    @r.message(Command("help"))
    async def start(m: Message):
        await asyncio.to_thread(db.upsert_user, m.from_user.id, m.from_user.username)
        await m.answer(HELP)

    @r.message(Command("list"))
    async def list_cmd(m: Message):
        rows = await asyncio.to_thread(db.list_products, m.from_user.id)
        if not rows:
            return await m.answer("Список пуст. Пришлите ссылку на товар.")
        await m.answer("🛒 <b>Ваши товары</b>\n\n" + "\n\n".join(product_line(x) for x in rows),
                       disable_web_page_preview=True)

    @r.message(Command("check"))
    async def check_cmd(m: Message, command: CommandObject):
        row = await _own(m, command.args)
        if not row:
            return await m.answer("Использование: /check <code>id</code> (id смотрите в /list)")
        await _do_check(m, row["id"])

    async def _do_check(target: Message, pid: int):
        wait = await target.answer("⏳ Проверяю…")
        res = await service.check(pid)
        await wait.delete()
        if res.error:
            return await target.answer(f"⚠️ Не удалось проверить: {err_text(res.error)}")
        txt = change_message(res) if res.changed else \
            f"✅ Цена без изменений: <b>{money(res.new_price, res.currency)}</b>\n{escape(res.title[:80])}"
        await target.answer(txt, disable_web_page_preview=True, reply_markup=item_kb(pid))

    @r.message(Command("checkall"))
    async def checkall_cmd(m: Message):
        rows = await asyncio.to_thread(db.list_products, m.from_user.id)
        if not rows:
            return await m.answer("Список пуст.")
        wait = await m.answer(f"⏳ Проверяю {len(rows)} шт. Это может занять время…")
        lines = []
        for row in rows:
            res = await service.check(row["id"])
            mark = "⚠️" if res.error else ("📉" if res.dropped else "📈" if res.changed else "➖")
            lines.append(f"{mark} #{row['id']} {escape(row['title'][:40])} — {money(res.new_price, res.currency)}")
        await wait.delete()
        await m.answer("\n".join(lines))

    @r.message(Command("history"))
    async def history_cmd(m: Message, command: CommandObject):
        row = await _own(m, command.args)
        if not row:
            return await m.answer("Использование: /history <code>id</code>")
        await _send_history(m, row)

    async def _send_history(target: Message, row):
        hist = await asyncio.to_thread(db.history, row["id"])
        stats = await asyncio.to_thread(db.price_stats, row["id"])
        await target.answer(history_text(row, hist, stats))

    @r.message(Command("target"))
    async def target_cmd(m: Message, command: CommandObject):
        parts = (command.args or "").split()
        row = await _own(m, parts[0] if parts else None)
        price = parse_price_value(parts[1]) if len(parts) > 1 else None
        if not row or price is None:
            return await m.answer("Использование: /target <code>id</code> <code>цена</code>")
        await asyncio.to_thread(db.set_target, row["id"], m.from_user.id, price or None)
        await m.answer(f"🎯 Сообщу, когда цена ≤ {money(price, row['currency'])}" if price
                       else "Желаемая цена сброшена.")

    @r.message(Command("remove"))
    async def remove_cmd(m: Message, command: CommandObject):
        row = await _own(m, command.args)
        if not row:
            return await m.answer("Использование: /remove <code>id</code>")
        await asyncio.to_thread(db.delete_product, row["id"], m.from_user.id)
        await m.answer("🗑 Товар удалён.")

    @r.message(Command("stats"))
    async def stats_cmd(m: Message):
        if m.from_user.id not in cfg.admin_ids:
            return
        s = await asyncio.to_thread(db.stats)
        await m.answer(f"👥 {s['users']} · 📦 {s['products']} · 📈 {s['points']} замеров")

    # --- ссылка в сообщении = добавить товар ---
    @r.message(F.text.regexp(URL_RE))
    async def add_by_link(m: Message):
        url = URL_RE.search(m.text).group(0)
        wait = await m.answer("⏳ Загружаю товар…")
        try:
            pid, created, shop, p = await service.add(m.from_user.id, m.from_user.username, url)
        except ValueError as e:
            await wait.edit_text(f"❌ {err_text(e)}")
            return
        except Exception as e:
            log.exception("add failed")
            await wait.edit_text(f"❌ Не удалось получить данные товара: {err_text(e)}")
            return
        head = "✅ Добавлено" if created else "ℹ️ Уже отслеживается"
        await wait.edit_text(
            f"{head}: <b>#{pid}</b>\n{escape(p.title[:100])}\n{shop_name(shop)} · <b>{money(p.price, p.currency)}</b>"
            + ("\n\n⚠️ Цена не определена — возможно, товара нет в наличии." if p.price is None else "")
            + f"\n\nЖелаемая цена: /target {pid} 1000",
            reply_markup=item_kb(pid), disable_web_page_preview=True)

    @r.message(F.text)
    async def fallback(m: Message):
        await m.answer("Пришлите ссылку на товар (" + ", ".join(v[0] for v in SHOPS.values()) + ") или /help")

    # --- inline-кнопки ---
    @r.callback_query(F.data.regexp(r"^(chk|his|del):\d+$"))
    async def cb(c: CallbackQuery):
        action, pid = c.data.split(":")
        row = await _own(c, pid)
        if not row:
            return await c.answer("Товар не найден", show_alert=True)
        await c.answer()
        if action == "chk":
            await _do_check(c.message, row["id"])
        elif action == "his":
            await _send_history(c.message, row)
        else:
            await asyncio.to_thread(db.delete_product, row["id"], c.from_user.id)
            await c.message.answer("🗑 Товар удалён.")

    return r


async def scheduler(bot: Bot, service: PriceService, interval_min: int):
    """Фоновая периодическая проверка всех товаров + рассылка уведомлений."""

    async def notify(res: CheckResult):
        if res.error or not (res.changed or res.reached_target):
            return
        try:
            await bot.send_message(res.user_id, change_message(res), disable_web_page_preview=True)
        except Exception:
            log.exception("Не удалось отправить уведомление %s", res.user_id)

    while True:
        await asyncio.sleep(interval_min * 60)
        try:
            await service.check_all(on_result=notify)
        except Exception:
            log.exception("Ошибка планировщика")


async def run(cfg: Config):
    if not cfg.bot_token:
        raise SystemExit("Не задан BOT_TOKEN (см. .env.example)")
    db = Database(cfg.db_path)
    service = PriceService(db, cfg)
    session_kwargs = {}
    if cfg.telegram_proxy:
        session_kwargs["proxy"] = cfg.telegram_proxy
    if cfg.telegram_api_url:
        session_kwargs["api"] = TelegramAPIServer.from_base(cfg.telegram_api_url)
        log.info("Telegram API через зеркало %s", cfg.telegram_api_url.split("/")[2])
    session = AiohttpSession(**session_kwargs)
    if cfg.telegram_proxy:
        log.info("Telegram API через прокси %s", cfg.telegram_proxy.split("@")[-1])
    bot = Bot(cfg.bot_token, session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(build_router(db, service, cfg))
    task = asyncio.create_task(scheduler(bot, service, cfg.check_interval_min))
    try:
        await dp.start_polling(bot)
    finally:
        task.cancel()
