"""Общая часть для DNS и Яндекс.Маркета: оба отдают Product в JSON-LD."""
import json

from price_monitor.models import Product
from .base import ParseError, clean_url, parse_price_value, to_float


def _iter_nodes(parsed):
    """JSON-LD бывает объектом, списком или {'@graph': [...]}."""
    if isinstance(parsed, list):
        for x in parsed:
            yield from _iter_nodes(x)
    elif isinstance(parsed, dict):
        if "@graph" in parsed:
            yield from _iter_nodes(parsed["@graph"])
        yield parsed


def extract_product_from_scripts(scripts: list[str], url: str) -> Product:
    product_data = None
    for text in scripts:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            continue
        product_data = next((n for n in _iter_nodes(parsed) if n.get("@type") == "Product"), None)
        if product_data:
            break
    if not product_data:
        raise ParseError(f"На странице {url} не найдена разметка Product (ld+json)")

    offers = product_data.get("offers") or {}
    if isinstance(offers, list):  # иногда список
        offers = offers[0] if offers else {}
    # AggregateOffer: lowPrice вместо price
    price = parse_price_value(offers.get("price", offers.get("lowPrice")))
    rating = to_float((product_data.get("aggregateRating") or {}).get("ratingValue"))
    return Product(
        title=product_data.get("name") or "Без названия",
        currency=offers.get("priceCurrency") or "RUB",
        price=price,
        rating=rating,
        url=clean_url(offers.get("url") or url) if str(offers.get("url", "")).startswith("http") else url,
    )
