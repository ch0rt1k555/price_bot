import logging
from pathlib import Path

from price_monitor.models import Product
from .base import PlaywrightError, PlaywrightTimeoutError, browser_page, validate_url
from .ldjson import extract_product_from_scripts

log = logging.getLogger("parsers.ym")


def parse_product(url: str, s) -> Product:
    url = validate_url(url)
    try:
        with browser_page(channel=s.browser_channel, headless=s.headless, visible=s.show_browser,
                          cookies_file=Path(s.data_dir) / "ym_cookies.json", stealth=True) as page:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("h1", timeout=15000)
            scripts = page.locator('script[type="application/ld+json"]').all_inner_texts()
            return extract_product_from_scripts(scripts, url)
    except PlaywrightTimeoutError as e:
        log.error("Таймаут Яндекс.Маркета %s", url)
        raise TimeoutError(f"Превышено время ожидания ответа от {url}") from e
    except PlaywrightError as e:
        log.error("Ошибка Playwright Яндекс.Маркета %s: %s", url, e)
        raise ConnectionError(f"Не удалось загрузить страницу {url}") from e
