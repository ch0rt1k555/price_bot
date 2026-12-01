"""Общие утилиты парсеров (раньше clean_url и логика браузера были скопированы в каждом файле)."""
import logging
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit, urlunsplit

USING_PATCHRIGHT = True
try:  # patchright — форк playwright с маскировкой автоматизации
    from patchright.sync_api import (  # type: ignore
        Error as PlaywrightError,
        TimeoutError as PlaywrightTimeoutError,
        sync_playwright,
    )
except ImportError:  # pragma: no cover
    USING_PATCHRIGHT = False
    from playwright.sync_api import (  # type: ignore
        Error as PlaywrightError,
        TimeoutError as PlaywrightTimeoutError,
        sync_playwright,
    )

log = logging.getLogger("parsers")

__all__ = [
    "PlaywrightError", "PlaywrightTimeoutError", "ParseError",
    "clean_url", "validate_url", "parse_price_value", "to_float", "browser_page",
]


class ParseError(Exception):
    """Не удалось получить данные товара (структура страницы, антибот и т.п.)."""


def clean_url(raw_url: str) -> str:
    cleaned = raw_url.replace("\n", "").replace("\r", "").strip()
    parts = urlsplit(cleaned)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def validate_url(url: str) -> str:
    if not url or not url.strip().startswith(("http://", "https://")):
        raise ValueError("Указана неверная ссылка на товар")
    return clean_url(url)


def parse_price_value(raw_price) -> float | None:
    """'1 234,50 ₽' / '1 234 ₽' / 1234 / '1234.5' -> float."""
    if raw_price is None or raw_price == "":
        return None
    if isinstance(raw_price, (int, float)):
        return float(raw_price)
    s = re.sub(r"[^\d.,]", "", str(raw_price))
    if not s:
        return None
    # '1.234,50' -> последняя запятая/точка — десятичный разделитель
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def to_float(value) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


@contextmanager
def browser_page(
    *,
    channel: str | None,
    headless: bool,
    visible: bool = False,
    cookies_file: Path | None = None,
    geolocation: tuple[float, float] | None = None,
    stealth: bool = False,
) -> Iterator:
    """Запускает браузер, отдаёт page, гарантированно закрывает всё и сохраняет cookies."""
    args = ["--disable-notifications", "--window-size=1920,1080"]
    if not headless and not visible:
        # «невидимое» окно, как в исходных парсерах
        args.append("--window-position=-32000,-32000")
    else:
        args.append("--disable-blink-features=AutomationControlled")

    ctx_manager = sync_playwright()
    # patchright уже сам маскирует автоматизацию и несовместим с playwright_stealth
    if stealth and not USING_PATCHRIGHT:
        try:
            from playwright_stealth import Stealth  # type: ignore

            ctx_manager = Stealth().use_sync(sync_playwright())
        except ImportError:
            log.warning("playwright_stealth не установлен — работаем без него")

    with ctx_manager as p:
        launch_kwargs = {"headless": headless, "args": args}
        if channel:
            launch_kwargs["channel"] = channel
        browser = p.chromium.launch(**launch_kwargs)
        try:
            ctx_kwargs = {
                "viewport": {"width": 1920, "height": 1080},
                "locale": "ru-RU",
                "timezone_id": "Europe/Moscow",
            }
            if cookies_file and cookies_file.exists():
                ctx_kwargs["storage_state"] = str(cookies_file)
            if geolocation:
                ctx_kwargs["permissions"] = ["geolocation"]
                ctx_kwargs["geolocation"] = {"latitude": geolocation[0], "longitude": geolocation[1]}
            context = browser.new_context(**ctx_kwargs)
            page = context.new_page()
            yield page
            if cookies_file:
                try:
                    context.storage_state(path=str(cookies_file))
                except PlaywrightError:  # pragma: no cover
                    log.warning("Не удалось сохранить cookies в %s", cookies_file)
        finally:
            browser.close()
