import re
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, BeforeValidator, ConfigDict, field_serializer
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from tracker.config import Settings
from tracker.storage import Price, PriceRepository, Ticker


class PriceResponse(BaseModel):
    """Публичное представление наблюдения."""

    model_config = ConfigDict(from_attributes=True)
    ticker: Ticker
    price: Decimal
    timestamp: int

    @field_serializer("price")
    def format_price(self, value: Decimal) -> str:
        return format(value, "f")


def _validate_date(value: str) -> date:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Ожидается дата в формате YYYY-MM-DD")
    return date.fromisoformat(value)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Создаёт API и пул соединений с временем жизни приложения."""
    settings = settings or Settings.from_env()
    engine = create_engine(settings.database_url, pool_pre_ping=True)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="Deribit Price Tracker", lifespan=lifespan)

    def repository() -> Iterator[PriceRepository]:
        with Session(engine) as session:
            yield PriceRepository(session)

    Repository = Annotated[PriceRepository, Depends(repository)]

    @app.get(
        "/prices", response_model=list[PriceResponse], summary="Вся история по тикеру"
    )
    def history(ticker: Ticker, prices: Repository) -> list[Price]:
        return prices.history(ticker)

    @app.get(
        "/prices/latest",
        response_model=PriceResponse,
        summary="Последняя цена по тикеру",
        responses={404: {"description": "Наблюдений для тикера ещё нет"}},
    )
    def latest(ticker: Ticker, prices: Repository) -> Price:
        observation = prices.latest(ticker)
        if observation is None:
            raise HTTPException(404, "Наблюдений для тикера ещё нет")
        return observation

    @app.get(
        "/prices/by-date",
        response_model=list[PriceResponse],
        summary="История за календарный день UTC",
    )
    def by_date(
        ticker: Ticker,
        day: Annotated[date, BeforeValidator(_validate_date), Query(alias="date")],
        prices: Repository,
    ) -> list[Price]:
        return prices.history(ticker, day)

    return app
