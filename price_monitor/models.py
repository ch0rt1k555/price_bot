from dataclasses import dataclass


@dataclass
class Product:
    """Результат работы любого парсера. Все парсеры возвращают именно его."""

    title: str
    currency: str = "RUB"
    price: float | None = None
    rating: float | None = None
    url: str = ""
