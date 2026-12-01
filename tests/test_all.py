import asyncio
import json
from types import SimpleNamespace

import pytest

from price_monitor.db import Database
from price_monitor.models import Product
from price_monitor.parsers import detect_shop
from price_monitor.parsers.base import ParseError, parse_price_value, validate_url
from price_monitor.parsers.ldjson import extract_product_from_scripts
from price_monitor.parsers.ozon import extract_ozon_product
from price_monitor.parsers.wildberries import extract_nm_id, extract_wb_product
from price_monitor.service import PriceService
from price_monitor.formatting import money, change_message


def test_price_parsing():
    assert parse_price_value("1 234 ₽") == 1234
    assert parse_price_value("1 234,50 ₽") == 1234.5
    assert parse_price_value("1.234,50") == 1234.5
    assert parse_price_value("1,234.50") == 1234.5
    assert parse_price_value(None) is None and parse_price_value("") is None and parse_price_value("абв") is None


def test_urls():
    assert detect_shop("https://www.ozon.ru/product/x-1/") == "ozon"
    assert detect_shop("https://www.wildberries.ru/catalog/1/detail.aspx") == "wb"
    assert detect_shop("https://www.dns-shop.ru/product/abc/") == "dns"
    assert detect_shop("https://market.yandex.ru/product--x/1") == "ym"
    assert detect_shop("https://evil-ozon.ru.example.com/") is None
    with pytest.raises(ValueError):
        validate_url("ftp://x")


def test_ozon():
    ws = {"webProductHeading-1": json.dumps({"title": "Чайник"}),
          "webPrice-2": json.dumps({"cardPrice": "1 999 ₽", "price": "2 500 ₽"}),
          "webSingleProductScore-3": json.dumps({"score": "4.8"}), "junk": 5}
    p = extract_ozon_product(ws, "u")
    assert (p.title, p.price, p.rating) == ("Чайник", 1999, 4.8)
    with pytest.raises(ParseError):
        extract_ozon_product({}, "u")


def test_wb_default_bug_fixed():
    payload = {"data": {"products": [{"id": 5, "brand": "B", "name": "N", "reviewRating": 4.5,
                                      "sizes": [{"price": {"product": 123450}}]}]}}
    # nm_id не совпадает — раньше падало (default был списком)
    p = extract_wb_product(payload, 999, "u")
    assert p.title == "B / N" and p.price == 1234.5 and p.rating == 4.5
    assert extract_nm_id("https://www.wildberries.ru/catalog/12345/detail.aspx") == 12345


def test_ldjson_variants():
    one = json.dumps({"@type": "Product", "name": "X", "offers": {"price": "10.5", "priceCurrency": "RUB"}})
    p = extract_product_from_scripts([one], "u")
    assert p.price == 10.5
    lst = json.dumps([{"@type": "BreadcrumbList"},
                      {"@type": "Product", "name": "Y", "offers": [{"price": 7}],
                       "aggregateRating": {"ratingValue": "4.1"}}])
    p = extract_product_from_scripts(["{bad", lst], "u")
    assert (p.title, p.price, p.rating) == ("Y", 7, 4.1)
    graph = json.dumps({"@graph": [{"@type": "Product", "name": "Z", "offers": {"lowPrice": 3}}]})
    assert extract_product_from_scripts([graph], "u").price == 3
    with pytest.raises(ParseError):
        extract_product_from_scripts([json.dumps({"@type": "Other"})], "u")


def test_db_and_service():
    db = Database(":memory:")
    prices = iter([1000.0, 900.0, 900.0])

    def fake_parser(url, s):
        return "ozon", Product(title="T", price=next(prices), rating=4.0, url=url)

    svc = PriceService(db, SimpleNamespace(max_browsers=1), parser=fake_parser)

    async def scenario():
        pid, created, shop, p = await svc.add(1, "u", "https://ozon.ru/p/1")
        assert created and p.price == 1000
        pid2, created2, *_ = await svc.add(1, "u", "https://ozon.ru/p/1")
        assert pid2 == pid and not created2
        db.set_target(pid, 1, 950)
        r = await svc.check(pid)          # 1000 -> 900
        assert r.dropped and r.reached_target
        r = await svc.check(pid)          # 900 -> 900
        assert not r.changed
        return pid

    # prices: add#1 -> 1000, add#2 -> 900 (дубль, но парсер вызывается), check -> 900...
    prices = iter([1000.0, 1000.0, 900.0, 900.0])
    pid = asyncio.run(scenario())
    st = db.price_stats(pid)
    assert st["min_price"] == 900 and st["n"] == 3
    assert db.get_product(pid, user_id=2) is None          # чужой товар недоступен
    assert not db.delete_product(pid, 2) and db.delete_product(pid, 1)
    assert db.history(pid) == []                            # каскадное удаление


def test_service_error_recorded():
    db = Database(":memory:")
    calls = {"n": 0}

    def parser(url, s):
        calls["n"] += 1
        if calls["n"] > 1:
            raise TimeoutError("slow")
        return "dns", Product(title="T", price=5, url=url)

    svc = PriceService(db, SimpleNamespace(max_browsers=1), parser=parser)

    async def go():
        pid, *_ = await svc.add(1, None, "https://www.dns-shop.ru/product/a/")
        return await svc.check(pid), pid

    r, pid = asyncio.run(go())
    assert r.error and not r.changed
    assert "TimeoutError" in db.get_product(pid)["last_error"]


def test_format():
    assert money(1234.5) == "1 234.5 ₽" and money(None) == "—" and money(1000) == "1 000 ₽"
