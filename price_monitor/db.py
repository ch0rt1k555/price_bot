import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY,           -- Telegram user id
    username    TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS products (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    shop            TEXT NOT NULL,
    url             TEXT NOT NULL,
    title           TEXT NOT NULL,
    currency        TEXT NOT NULL DEFAULT 'RUB',
    current_price   REAL,
    current_rating  REAL,
    target_price    REAL,                      -- уведомить, когда цена <= target_price
    last_checked    TEXT,
    last_error      TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, url)
);
CREATE TABLE IF NOT EXISTS price_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    price       REAL,
    rating      REAL,
    currency    TEXT NOT NULL DEFAULT 'RUB',
    checked_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_history_product ON price_history(product_id, checked_at);
CREATE INDEX IF NOT EXISTS idx_products_user ON products(user_id);
"""


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False) if self.path == ":memory:" else None
        with self.conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self):
        """Короткоживущее соединение на операцию — безопасно для asyncio.to_thread."""
        c = self._memory_conn or sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        if not self._memory_conn:
            c.execute("PRAGMA journal_mode = WAL")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            if not self._memory_conn:
                c.close()

    # ---- users ----
    def upsert_user(self, user_id: int, username: str | None):
        with self.conn() as c:
            c.execute(
                "INSERT INTO users (id, username) VALUES (?, ?) "
                "ON CONFLICT(id) DO UPDATE SET username = excluded.username",
                (user_id, username),
            )

    # ---- products ----
    def add_product(self, user_id, shop, url, title, currency, price, rating) -> tuple[int, bool]:
        """Возвращает (id, created). Если ссылка уже отслеживается — (id, False)."""
        with self.conn() as c:
            row = c.execute("SELECT id FROM products WHERE user_id=? AND url=?", (user_id, url)).fetchone()
            if row:
                return row["id"], False
            cur = c.execute(
                "INSERT INTO products (user_id, shop, url, title, currency, current_price, "
                "current_rating, last_checked) VALUES (?,?,?,?,?,?,?, datetime('now'))",
                (user_id, shop, url, title, currency, price, rating),
            )
            pid = cur.lastrowid
            c.execute(
                "INSERT INTO price_history (product_id, price, rating, currency) VALUES (?,?,?,?)",
                (pid, price, rating, currency),
            )
            return pid, True

    def get_product(self, product_id: int, user_id: int | None = None):
        q, a = "SELECT * FROM products WHERE id = ?", [product_id]
        if user_id is not None:
            q += " AND user_id = ?"
            a.append(user_id)
        with self.conn() as c:
            return c.execute(q, a).fetchone()

    def list_products(self, user_id: int):
        with self.conn() as c:
            return c.execute("SELECT * FROM products WHERE user_id = ? ORDER BY id", (user_id,)).fetchall()

    def all_products(self):
        with self.conn() as c:
            return c.execute("SELECT * FROM products ORDER BY id").fetchall()

    def delete_product(self, product_id: int, user_id: int) -> bool:
        with self.conn() as c:
            return c.execute("DELETE FROM products WHERE id=? AND user_id=?", (product_id, user_id)).rowcount > 0

    def set_target(self, product_id: int, user_id: int, target: float | None) -> bool:
        with self.conn() as c:
            return c.execute(
                "UPDATE products SET target_price=? WHERE id=? AND user_id=?", (target, product_id, user_id)
            ).rowcount > 0

    def record_check(self, product_id, currency, price, rating):
        """Обновляет текущие значения и пишет точку в историю (в одной транзакции)."""
        with self.conn() as c:
            c.execute(
                "UPDATE products SET current_price=?, current_rating=?, currency=?, "
                "last_checked=datetime('now'), last_error=NULL WHERE id=?",
                (price, rating, currency, product_id),
            )
            c.execute(
                "INSERT INTO price_history (product_id, price, rating, currency) VALUES (?,?,?,?)",
                (product_id, price, rating, currency),
            )

    def record_error(self, product_id: int, error: str):
        with self.conn() as c:
            c.execute("UPDATE products SET last_error=?, last_checked=datetime('now') WHERE id=?",
                      (error[:300], product_id))

    def history(self, product_id: int, limit: int = 15):
        with self.conn() as c:
            return c.execute(
                "SELECT price, rating, currency, checked_at FROM price_history "
                "WHERE product_id=? ORDER BY id DESC LIMIT ?", (product_id, limit)).fetchall()

    def price_stats(self, product_id: int):
        with self.conn() as c:
            return c.execute(
                "SELECT MIN(price) AS min_price, MAX(price) AS max_price, COUNT(*) AS n "
                "FROM price_history WHERE product_id=? AND price IS NOT NULL", (product_id,)).fetchone()

    def stats(self) -> dict:
        with self.conn() as c:
            return {
                "users": c.execute("SELECT COUNT(*) FROM users").fetchone()[0],
                "products": c.execute("SELECT COUNT(*) FROM products").fetchone()[0],
                "points": c.execute("SELECT COUNT(*) FROM price_history").fetchone()[0],
            }
