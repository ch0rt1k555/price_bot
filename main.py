import asyncio
import logging
from logging.handlers import RotatingFileHandler

from price_monitor.bot import run
from price_monitor.config import load_config

if __name__ == "__main__":
    cfg = load_config()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[logging.StreamHandler(),
                  RotatingFileHandler(cfg.data_dir / "bot.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")],
    )
    asyncio.run(run(cfg))
