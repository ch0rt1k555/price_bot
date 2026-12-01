"""Бизнес-логика без привязки к Telegram — удобно тестировать."""
import asyncio
import logging
from dataclasses import dataclass
from typing import Callable

from .db import Database
from .models import Product
from .parsers import parse_product as _parse

log = logging.getLogger("service")

MAX_PRODUCTS_PER_USER = 30


@dataclass
class CheckResult:
    product_id: int
    user_id: int
    title: str
    url: str
    currency: str
    old_price: float | None
    new_price: float | None
    target_price: float | None
    error: str | None = None

    @property
    def changed(self) -> bool:
        return self.error is None and self.old_price != self.new_price

    @property
    def dropped(self) -> bool:
        return self.changed and None not in (self.old_price, self.new_price) and self.new_price < self.old_price

    @property
    def reached_target(self) -> bool:
        return (self.target_price is not None and self.new_price is not None
                and self.new_price <= self.target_price
                and (self.old_price is None or self.old_price > self.target_price))


class PriceService:
    def __init__(self, db: Database, settings, parser: Callable[[str, object], tuple[str, Product]] = _parse):
        self.db = db
        self.settings = settings
        self._parser = parser
        # браузеры тяжёлые — ограничиваем параллелизм
        self._sem = asyncio.Semaphore(max(1, getattr(settings, "max_browsers", 1)))

    async def _fetch(self, url: str) -> tuple[str, Product]:
        async with self._sem:
            return await asyncio.to_thread(self._parser, url, self.settings)

    async def add(self, user_id: int, username: str | None, url: str):
        await asyncio.to_thread(self.db.upsert_user, user_id, username)
        if len(await asyncio.to_thread(self.db.list_products, user_id)) >= MAX_PRODUCTS_PER_USER:
            raise ValueError(f"Достигнут лимит: {MAX_PRODUCTS_PER_USER} товаров")
        shop, p = await self._fetch(url)
        pid, created = await asyncio.to_thread(
            self.db.add_product, user_id, shop, p.url or url, p.title, p.currency, p.price, p.rating)
        return pid, created, shop, p

    async def check(self, product_id: int) -> CheckResult:
        row = await asyncio.to_thread(self.db.get_product, product_id)
        if row is None:
            raise LookupError(f"Товар {product_id} не найден")
        base = dict(product_id=row["id"], user_id=row["user_id"], title=row["title"], url=row["url"],
                    currency=row["currency"], old_price=row["current_price"], target_price=row["target_price"])
        try:
            _, p = await self._fetch(row["url"])
        except Exception as e:  # парсеры бросают ValueError/ParseError/TimeoutError/ConnectionError
            log.warning("Ошибка проверки %s: %s", product_id, e)
            await asyncio.to_thread(self.db.record_error, product_id, f"{type(e).__name__}: {e}")
            return CheckResult(**base, new_price=row["current_price"], error=str(e))
        await asyncio.to_thread(self.db.record_check, product_id, p.currency, p.price, p.rating)
        return CheckResult(**{**base, "currency": p.currency}, new_price=p.price)

    async def check_all(self, on_result: Callable[[CheckResult], "asyncio.Future | None"] | None = None):
        results = []
        for row in await asyncio.to_thread(self.db.all_products):
            r = await self.check(row["id"])
            results.append(r)
            if on_result:
                await on_result(r)
        return results
