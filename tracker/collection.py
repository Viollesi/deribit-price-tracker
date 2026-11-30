import time
from collections.abc import Callable

from tracker.deribit import DeribitClient
from tracker.storage import PriceRepository, Ticker


async def collect_price(
    ticker: Ticker,
    client: DeribitClient,
    repository: PriceRepository,
    clock: Callable[[], float] = time.time,
) -> None:
    """Фиксирует время получения цены и добавляет отдельную запись в историю."""
    price = await client.index_price(ticker)
    repository.save(ticker, price, int(clock()))
