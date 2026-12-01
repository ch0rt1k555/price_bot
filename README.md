# Price Monitor Bot

Telegram-бот слежения за ценами: Ozon, Wildberries, DNS, Яндекс Маркет. Хранилище — SQLite.

## Запуск
```
pip install -r requirements.txt
patchright install chrome        # или: playwright install chromium (и BROWSER_CHANNEL= пустой)
cp .env.example .env             # впишите BOT_TOKEN
python main.py
```
Тесты: `pytest tests`

## Структура
- `price_monitor/parsers/` — парсеры (общий интерфейс `parse_product(url, settings) -> Product`)
- `price_monitor/db.py` — SQLite: users, products, price_history
- `price_monitor/service.py` — добавление/проверка товаров, детект снижения цены и достижения целевой цены
- `price_monitor/bot.py` — aiogram 3: команды, inline-кнопки, фоновый планировщик
- `data/` — БД, cookies магазинов, логи

На сервере без экрана при `HEADLESS=0` запускайте через `xvfb-run python main.py`.
