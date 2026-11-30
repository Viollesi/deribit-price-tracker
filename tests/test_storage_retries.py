import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock, Mock, call

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from tracker.collection import collect_price
from tracker.deribit import DeribitClient
from tracker.storage import Base, PriceRepository, Ticker


@pytest.mark.parametrize(
    "commit_succeeded", [False, True], ids=["before-insert", "lost-commit-ack"]
)
def test_retries_same_observation_after_connection_loss(
    tmp_path, monkeypatch, commit_succeeded
):
    engine = create_engine(f"sqlite:///{tmp_path / 'prices.db'}")
    Base.metadata.create_all(engine)
    sleep = Mock()
    monkeypatch.setattr("tracker.storage.sleep", sleep)
    client = Mock(spec=DeribitClient)
    client.index_price = AsyncMock(return_value=Decimal("123.45"))
    clock = Mock(return_value=1000.9)
    with Session(engine) as session:
        method = "commit" if commit_succeeded else "execute"
        original = getattr(session, method)
        attempts = 0

        def disconnect_once(*args):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                if commit_succeeded:
                    original(*args)
                raise OperationalError(None, None, OSError("disconnected"))
            return original(*args)

        monkeypatch.setattr(session, method, disconnect_once)
        asyncio.run(collect_price(Ticker.BTC, client, PriceRepository(session), clock))
    with Session(engine) as session:
        history = PriceRepository(session).history(Ticker.BTC)
        assert [(row.price, row.timestamp) for row in history] == [
            (Decimal("123.45"), 1000)
        ]
    engine.dispose()
    assert attempts == 2
    client.index_price.assert_awaited_once_with(Ticker.BTC)
    clock.assert_called_once_with()
    sleep.assert_called_once_with(5)


@pytest.mark.parametrize(
    "error_type, delays", [(OperationalError, [5, 10]), (IntegrityError, [])]
)
def test_write_stops_after_retry_budget_or_permanent_error(
    monkeypatch, error_type, delays
):
    session = Mock(spec=Session)
    error = error_type(None, None, OSError("write failed"))
    session.execute.side_effect = error
    sleep = Mock()
    monkeypatch.setattr("tracker.storage.sleep", sleep)
    with pytest.raises(error_type) as failure:
        PriceRepository(session).save(Ticker.ETH, Decimal("10"), 1000)
    assert failure.value is error
    assert session.execute.call_count == 1 + len(delays)
    assert sleep.call_args_list == [call(delay) for delay in delays]
