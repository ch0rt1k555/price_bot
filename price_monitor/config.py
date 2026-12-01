import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    bot_token: str
    db_path: Path
    check_interval_min: int
    browser_channel: str | None
    headless: bool
    show_browser: bool
    telegram_proxy: str | None
    telegram_api_url: str | None
    max_browsers: int
    dns_lat: float
    dns_lon: float
    admin_ids: frozenset[int]
    data_dir: Path


def load_config() -> Config:
    data_dir = Path(os.getenv("DATA_DIR", "data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    return Config(
        bot_token=os.getenv("BOT_TOKEN", ""),
        db_path=Path(os.getenv("DB_PATH", str(data_dir / "price_monitor.db"))),
        check_interval_min=int(os.getenv("CHECK_INTERVAL_MIN", "60")),
        browser_channel=os.getenv("BROWSER_CHANNEL", "chrome") or None,
        headless=_bool("HEADLESS", "0"),
        show_browser=_bool("SHOW_BROWSER", "0"),
        telegram_proxy=os.getenv("TELEGRAM_PROXY", "").strip() or None,
        telegram_api_url=os.getenv("TELEGRAM_API_URL", "").strip().rstrip("/") or None,
        max_browsers=int(os.getenv("MAX_BROWSERS", "1")),
        dns_lat=float(os.getenv("DNS_LAT", "43.0246")),
        dns_lon=float(os.getenv("DNS_LON", "44.6818")),
        admin_ids=frozenset(
            int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()
        ),
        data_dir=data_dir,
    )
