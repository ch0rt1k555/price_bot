import logging
from pathlib import Path

from price_monitor.models import Product
from .base import PlaywrightError, PlaywrightTimeoutError, browser_page, validate_url
from .ldjson import extract_product_from_scripts

log = logging.getLogger("parsers.dns")


def parse_product(url: str, s) -> Product:
    url = validate_url(url)
    try:
        with browser_page(channel=s.browser_channel, headless=s.headless, visible=s.show_browser,
                          cookies_file=Path(s.data_dir) / "dns_cookies.json",
                          geolocation=(s.dns_lat, s.dns_lon), stealth=True) as page:
            page.goto(url, wait_until="commit", timeout=45000)
            page.wait_for_selector('script[type="application/ld+json"]', state="attached", timeout=30000)
            scripts = page.locator('script[type="application/ld+json"]').all_inner_texts()
            return extract_product_from_scripts(scripts, url)
    except PlaywrightTimeoutError as e:
        log.error("Таймаут DNS %s", url)
        raise TimeoutError(f"Превышено время ожидания ответа от {url}") from e
    except PlaywrightError as e:
        log.error("Ошибка Playwright DNS %s: %s", url, e)
        raise ConnectionError(f"Не удалось загрузить страницу {url}") from e
