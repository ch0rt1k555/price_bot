from html import escape

from .parsers import shop_name

SYMBOLS = {"RUB": "₽", "USD": "$", "EUR": "€", "KZT": "₸", "BYN": "Br"}


def money(value, currency="RUB") -> str:
    if value is None:
        return "—"
    s = f"{value:,.2f}".replace(",", " ").rstrip("0").rstrip(".") if value % 1 else f"{value:,.0f}".replace(",", " ")
    return f"{s} {SYMBOLS.get(currency, currency)}"


def product_line(row) -> str:
    return (f"<b>#{row['id']}</b> {escape(row['title'][:70])}\n"
            f"   {shop_name(row['shop'])} · {money(row['current_price'], row['currency'])}"
            + (f" · 🎯 {money(row['target_price'], row['currency'])}" if row["target_price"] else "")
            + (" · ⚠️ ошибка проверки" if row["last_error"] else ""))


def change_message(r) -> str:
    t = escape(r.title[:80])
    link = f'<a href="{escape(r.url)}">{t}</a>'
    if r.reached_target:
        head = "🎯 <b>Достигнута желаемая цена!</b>"
    elif r.dropped:
        head = "📉 <b>Цена снизилась</b>"
    else:
        head = "📈 <b>Цена выросла</b>" if (r.old_price and r.new_price and r.new_price > r.old_price) else "ℹ️ <b>Цена изменилась</b>"
    msg = f"{head}\n{link}\n{money(r.old_price, r.currency)} → <b>{money(r.new_price, r.currency)}</b>"
    if None not in (r.old_price, r.new_price) and r.old_price:
        pct = (r.new_price - r.old_price) / r.old_price * 100
        msg += f" ({pct:+.1f}%)"
    return msg


def history_text(row, hist, stats) -> str:
    lines = [f"📊 <b>{escape(row['title'][:70])}</b>"]
    if stats and stats["n"]:
        lines.append(f"Мин: {money(stats['min_price'], row['currency'])} · "
                     f"Макс: {money(stats['max_price'], row['currency'])} · замеров: {stats['n']}")
    lines.append("")
    for h in hist:
        lines.append(f"<code>{h['checked_at'][:16]}</code>  {money(h['price'], h['currency'])}")
    return "\n".join(lines)
