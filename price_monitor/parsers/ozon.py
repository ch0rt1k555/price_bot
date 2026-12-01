import json
import logging
from pathlib import Path
from urllib.parse import quote, urlsplit

from price_monitor.models import Product
from .ldjson import extract_product_from_scripts
from .base import (ParseError, PlaywrightError, PlaywrightTimeoutError, browser_page,
                   parse_price_value, to_float, validate_url)

log = logging.getLogger("parsers.ozon")


def extract_ozon_product(widget_states: dict, url: str) -> Product:
    title = price = rating = None
    for key, value in widget_states.items():
        if not isinstance(value, str):
            continue
        try:
            if key.startswith("webProductHeading"):
                title = json.loads(value).get("title")
            elif key.startswith("webPrice"):
                d = json.loads(value)
                price = parse_price_value(d.get("cardPrice") or d.get("price") or d.get("originalPrice"))
            elif key.startswith("webSingleProductScore"):
                rating = json.loads(value).get("score")
        except json.JSONDecodeError:
            log.warning("Битый JSON в виджете %s", key)
    if not title:
        raise ParseError(f"Не удалось извлечь данные товара Ozon со страницы {url}")
    return Product(title=title, currency="RUB", price=price, rating=to_float(rating), url=url)


def wait_captcha(page, s, timeout_ms: int = 180_000) -> None:
    """Если Ozon показал капчу: в режиме SHOW_BROWSER=1 ждём, пока человек её пройдёт."""
    if "captcha" not in page.title().lower() and "captcha" not in page.url.lower():
        return
    if not getattr(s, "show_browser", False):
        raise ParseError("Ozon показал капчу. Запустите бота с SHOW_BROWSER=1 в .env и один раз "
                         "пройдите её вручную в открывшемся окне браузера.")
    log.warning("Ozon показал капчу — ждём, пока вы пройдёте её в окне браузера (до 3 минут)")
    page.wait_for_function(
        "() => !document.title.toLowerCase().includes('captcha') && !location.href.includes('captcha')",
        timeout=timeout_ms)


def parse_product(url: str, s) -> Product:
    url = validate_url(url)
    api = f"/api/entrypointapi.bx/page/json/v2?url={quote(urlsplit(url).path)}"
    try:
        with browser_page(channel=s.browser_channel, headless=s.headless, visible=s.show_browser,
                          cookies_file=Path(s.data_dir) / "ozon_cookies.json") as page:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            wait_captcha(page, s)
            page.wait_for_selector("h1", timeout=25000)
            # fetch из контекста страницы — запрос идёт с теми же cookies/заголовками, что и у браузера
            text = page.evaluate(
                """async (endpoint) => {
                    const r = await fetch(endpoint, {headers: {"Accept": "application/json",
                                                               "x-o3-app-name": "dweb_client"}});
                    return await r.text();
                }""", api)
            data_dir = Path(s.data_dir)
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                payload = {}
            ws = payload.get("widgetStates") or {}
            try:
                return extract_ozon_product(ws, url)
            except ParseError:
                log.warning("Ozon API без нужных виджетов. keys=%s widgets=%s начало=%.300s",
                            list(payload)[:15], list(ws)[:30], text)
                try:  # сохраняем ответ для диагностики
                    (data_dir / "ozon_debug.txt").write_text(text[:200000], encoding="utf-8")
                except OSError:
                    pass
            # запасной путь: разметка JSON-LD прямо на странице
            scripts = page.locator('script[type="application/ld+json"]').all_inner_texts()
            try:
                return extract_product_from_scripts(scripts, url)
            except ParseError:
                pass
            title = page.title()
            raise ParseError(
                f"Ozon не отдал данные товара (заголовок страницы: {title!r}). "
                "Возможно, сработала антибот-защита: попробуйте позже или HEADLESS=0.")
    except PlaywrightTimeoutError as e:
        log.error("Таймаут Ozon %s", url)
        raise TimeoutError(f"Превышено время ожидания ответа от {url}") from e
    except PlaywrightError as e:
        log.error("Ошибка Playwright Ozon %s: %s", url, e)
        raise ConnectionError(f"Не удалось загрузить страницу {url}") from e
