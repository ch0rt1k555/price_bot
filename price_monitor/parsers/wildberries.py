import logging
import re
from pathlib import Path

from price_monitor.models import Product
from .base import (ParseError, PlaywrightError, PlaywrightTimeoutError, browser_page,
                   to_float, validate_url)

log = logging.getLogger("parsers.wb")


def extract_nm_id(url: str) -> int:
    m = re.search(r"/catalog/(\d+)", url)
    if not m:
        raise ValueError(f"Не удалось извлечь артикул WB из ссылки: {url}")
    return int(m.group(1))


def extract_wb_product(payload: dict, nm_id: int, url: str) -> Product:
    products = (payload.get("data") or {}).get("products") or payload.get("products") or []
    if not products:
        raise ParseError(f"Товар с артикулом {nm_id} не найден в ответе WB")
    # ИСПРАВЛЕНО: в исходнике default был `products` (список), а не products[0]
    item = next((p for p in products if p.get("id") == nm_id), products[0])
    brand = item.get("brand", "")
    name = item.get("name", "Без названия")
    title = f"{brand} / {name}".strip(" /") if brand else name

    price = None
    for size in item.get("sizes") or []:
        info = size.get("price") or {}
        if "product" in info:  # цена в копейках
            price = round(info["product"] / 100, 2)
            break
    rating = item.get("reviewRating") or item.get("rating")
    return Product(title=title, currency="RUB", price=price, rating=to_float(rating), url=url)


def parse_product(url: str, s) -> Product:
    url = validate_url(url)
    nm_id = extract_nm_id(url)
    try:
        with browser_page(channel=s.browser_channel, headless=s.headless, visible=s.show_browser,
                          cookies_file=Path(s.data_dir) / "wb_cookies.json") as page:
            # перехватываем запрос карточки, который WB делает сам
            with page.expect_response(
                lambda r: "card" in r.url and "detail" in r.url and r.status == 200,
                timeout=30000,
            ) as info:
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
            return extract_wb_product(info.value.json(), nm_id, url)
    except PlaywrightTimeoutError as e:
        log.error("Таймаут API WB для %s", url)
        raise TimeoutError(f"Превышено время ожидания ответа от {url}") from e
    except PlaywrightError as e:
        log.error("Ошибка Playwright WB %s: %s", url, e)
        raise ConnectionError(f"Не удалось загрузить страницу {url}") from e
