"""Единая точка входа: определяет магазин по домену и вызывает нужный парсер."""
from urllib.parse import urlsplit

from price_monitor.models import Product
from . import dns, ozon, wildberries, yandex_market
from .base import ParseError, validate_url

SHOPS = {
    "ozon": ("Ozon", ("ozon.ru",), ozon),
    "wb": ("Wildberries", ("wildberries.ru", "wb.ru"), wildberries),
    "dns": ("DNS", ("dns-shop.ru",), dns),
    "ym": ("Яндекс Маркет", ("market.yandex.ru", "market.yandex.com"), yandex_market),
}


def detect_shop(url: str) -> str | None:
    host = (urlsplit(url.strip()).hostname or "").lower()
    for code, (_, domains, _) in SHOPS.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            return code
    return None


def shop_name(code: str) -> str:
    return SHOPS[code][0] if code in SHOPS else code


def parse_product(url: str, settings) -> tuple[str, Product]:
    """Возвращает (код магазина, Product). Блокирующая функция — звать через to_thread."""
    url = validate_url(url)
    code = detect_shop(url)
    if code is None:
        raise ValueError("Магазин не поддерживается. Доступны: " + ", ".join(v[0] for v in SHOPS.values()))
    return code, SHOPS[code][2].parse_product(url, settings)


__all__ = ["parse_product", "detect_shop", "shop_name", "ParseError", "SHOPS"]
