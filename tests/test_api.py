from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from tracker.api import create_app
from tracker.config import Settings
from tracker.storage import Base, PriceRepository, Ticker


@pytest.fixture
def database_url(tmp_path):
    url = URL.create("sqlite", database=str(tmp_path / "prices.db"))
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    engine.dispose()
    return url


@pytest.fixture
def client(database_url):
    with TestClient(create_app(Settings(database_url, "https://unused.test"))) as http:
        yield http


@pytest.fixture
def observations(database_url):
    engine = create_engine(database_url)
    midnight = 1795996800
    with Session(engine) as session:
        repository = PriceRepository(session)
        for ticker, price, timestamp in [
            (Ticker.BTC, 11, midnight + 86400),
            (Ticker.BTC, 12, midnight),
            (Ticker.BTC, 13, midnight - 1),
            (Ticker.BTC, 14, midnight + 86399),
            (Ticker.BTC, 15, midnight + 86400),
            (Ticker.ETH, 99, midnight + 99999),
        ]:
            repository.save(ticker, Decimal(price), timestamp)
    engine.dispose()


def test_history_and_latest_are_ordered_per_ticker(client, observations):
    history = client.get("/prices", params={"ticker": "btc_usd"})
    assert history.status_code == 200
    rows = history.json()
    assert [Decimal(row["price"]) for row in rows] == [13, 12, 14, 11, 15]
    assert all(row["ticker"] == "btc_usd" for row in rows)
    latest = client.get("/prices/latest", params={"ticker": "btc_usd"})
    assert latest.status_code == 200
    assert latest.json() == rows[-1]
    assert set(latest.json()) == {"ticker", "price", "timestamp"}
    assert isinstance(latest.json()["price"], str)
    assert isinstance(latest.json()["timestamp"], int)


def test_date_uses_half_open_utc_interval(client, observations):
    result = client.get(
        "/prices/by-date", params={"ticker": "btc_usd", "date": "2026-11-30"}
    )
    assert result.status_code == 200
    assert [Decimal(row["price"]) for row in result.json()] == [12, 14]


@pytest.mark.parametrize("route", ["/prices", "/prices/by-date?date=2026-11-30"])
def test_empty_history(client, route):
    response = client.get(route, params={"ticker": "eth_usd", "date": "2026-11-30"})
    assert response.status_code == 200
    assert response.json() == []


def test_empty_latest(client):
    assert client.get("/prices/latest?ticker=eth_usd").status_code == 404


@pytest.mark.parametrize("route", ["/prices", "/prices/latest", "/prices/by-date"])
@pytest.mark.parametrize("ticker", [None, "btc"])
def test_ticker_is_required_and_validated(client, route, ticker):
    params = {"date": "2026-11-30"}
    if ticker is not None:
        params["ticker"] = ticker
    assert client.get(route, params=params).status_code == 422


@pytest.mark.parametrize(
    "day", [None, "", "2026-02-30", "20261130", "2026-11-30T00:00:00", "0"]
)
def test_date_is_required_and_strict(client, day):
    params = {"ticker": "eth_usd"}
    if day is not None:
        params["date"] = day
    assert client.get("/prices/by-date", params=params).status_code == 422


def test_openapi_describes_wire_types(client):
    schema = client.get("/openapi.json").json()
    fields = schema["components"]["schemas"]["PriceResponse"]["properties"]
    assert fields["price"]["type"] == "string"
    assert fields["timestamp"]["type"] == "integer"
    date_param = next(
        param
        for param in schema["paths"]["/prices/by-date"]["get"]["parameters"]
        if param["name"] == "date"
    )
    assert date_param["required"] and date_param["schema"]["format"] == "date"
