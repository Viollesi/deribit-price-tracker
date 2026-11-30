import asyncio
import logging
import sys

import aiohttp
from celery import Celery
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from tracker.collection import collect_price
from tracker.config import Settings
from tracker.deribit import DeribitClient, TemporaryDeribitError
from tracker.storage import PriceRepository, Ticker


async def _collect(ticker: Ticker, settings: Settings) -> None:
    engine = create_engine(settings.database_url, poolclass=NullPool)
    try:
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=10)
        ) as http:
            with Session(engine) as session:
                await collect_price(
                    ticker,
                    DeribitClient(http, settings.deribit_base_url),
                    PriceRepository(session),
                )
    finally:
        engine.dispose()


def create_celery(settings: Settings) -> Celery:
    """Создаёт приложение с отдельной периодической задачей для каждого индекса."""
    app = Celery("tracker", broker="redis://127.0.0.1:6379/0")
    app.conf.update(
        timezone="UTC",
        task_ignore_result=True,
        beat_schedule={
            f"collect-{ticker}": {
                "task": "tracker.collect",
                "schedule": 60.0,
                "args": (ticker.value,),
            }
            for ticker in Ticker
        },
    )
    logger = logging.getLogger(__name__)

    @app.task(name="tracker.collect", bind=True, shared=False, max_retries=2)
    def collect(task, ticker: str) -> None:
        try:
            asyncio.run(_collect(Ticker(ticker), settings))
        except TemporaryDeribitError as exc:
            logger.warning("Сбой сбора %s: %s", ticker, exc)
            raise task.retry(exc=exc, countdown=5 * (task.request.retries + 1))
        except Exception:
            logger.exception("Не удалось сохранить наблюдение %s", ticker)
            raise
        logger.info("Сохранено наблюдение %s", ticker)

    return app


if __name__ == "__main__":
    sys.exit(create_celery(Settings.from_env()).start(argv=sys.argv[1:]))
