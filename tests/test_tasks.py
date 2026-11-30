from unittest.mock import patch

from sqlalchemy import URL

from tracker.config import Settings
from tracker.deribit import TemporaryDeribitError
from tracker.storage import Ticker
from tracker.tasks import create_celery


def test_only_failing_ticker_retries_and_next_cycle_recovers():
    settings = Settings(URL.create("sqlite"), "https://unused.test")
    app = create_celery(settings)
    task = app.tasks["tracker.collect"]
    attempts = []
    exchange_offline = True

    async def collect(ticker, settings):
        attempts.append(ticker)
        if exchange_offline and ticker == Ticker.ETH:
            raise TemporaryDeribitError("HTTP 503")

    with patch("tracker.tasks._collect", collect):
        for ticker in Ticker:
            schedule = app.conf.beat_schedule[f"collect-{ticker}"]
            assert schedule["schedule"] == 60
            result = task.apply(args=schedule["args"])
            assert result.successful() == (ticker == Ticker.BTC)
        exchange_offline = False
        assert task.apply(args=("eth_usd",)).successful()

    assert attempts == [Ticker.BTC, Ticker.ETH, Ticker.ETH, Ticker.ETH, Ticker.ETH]
