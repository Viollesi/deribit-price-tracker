import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import aiohttp
import pytest

from tracker.collection import collect_price
from tracker.deribit import DeribitClient, DeribitError, TemporaryDeribitError
from tracker.storage import PriceRepository, Ticker


def client_with_response(body, status=200):
    async def read_json(*, loads):
        return loads(body)

    session = Mock(spec=aiohttp.ClientSession)
    response = AsyncMock()
    response.status = status
    response.json.side_effect = read_json
    session.get.return_value = AsyncMock()
    session.get.return_value.__aenter__.return_value = response
    return DeribitClient(session, "https://exchange.test/api/v2")


@pytest.mark.parametrize("ticker", list(Ticker))
def test_collection_preserves_index_price_and_receipt_time(ticker):
    client = client_with_response(
        '{"result":{"index_price":12345.678901234567890123,"estimated_delivery_price":9}}'
    )
    repository = Mock(spec=PriceRepository)
    asyncio.run(collect_price(ticker, client, repository, clock=lambda: 1000.9))
    client.session.get.assert_called_once_with(
        "https://exchange.test/api/v2/public/get_index_price",
        params={"index_name": ticker.value},
    )
    repository.save.assert_called_once_with(
        ticker, Decimal("12345.678901234567890123"), 1000
    )


@pytest.mark.parametrize(
    ("body", "status", "error"),
    [
        ('{"error":{"code":-32602}}', 200, DeribitError),
        ('{"error":{"code":10028}}', 200, TemporaryDeribitError),
        ('{"error":{"code":13028}}', 200, TemporaryDeribitError),
        ('{"error":{"code":10066}}', 200, TemporaryDeribitError),
        ('{"error":{"code":10028}}', 400, TemporaryDeribitError),
        ('{"error":{"code":-32602}}', 400, DeribitError),
        ('{"result":{"index_price":10}}', 400, DeribitError),
        ("", 429, TemporaryDeribitError),
        ("", 503, TemporaryDeribitError),
        ("", 403, DeribitError),
        ("not JSON", 200, DeribitError),
        ("[]", 200, DeribitError),
        ('{"result":{"estimated_delivery_price":10}}', 200, DeribitError),
        ('{"result":{"index_price":"3"}}', 200, DeribitError),
        ('{"result":{"index_price":true}}', 200, DeribitError),
        ('{"result":{"index_price":NaN}}', 200, DeribitError),
        ('{"result":{"index_price":0}}', 200, DeribitError),
    ],
)
def test_unsuccessful_response_creates_no_observation(body, status, error):
    repository = Mock(spec=PriceRepository)
    with pytest.raises(error) as failure:
        asyncio.run(
            collect_price(Ticker.ETH, client_with_response(body, status), repository)
        )
    assert type(failure.value) is error
    repository.save.assert_not_called()


@pytest.mark.parametrize(
    "failure", [TimeoutError(), aiohttp.ClientConnectionError("offline")]
)
def test_network_failure_is_temporary(failure):
    client = client_with_response("")
    client.session.get.side_effect = failure
    repository = Mock(spec=PriceRepository)
    with pytest.raises(TemporaryDeribitError):
        asyncio.run(collect_price(Ticker.BTC, client, repository))
    repository.save.assert_not_called()
