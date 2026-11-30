import logging
from datetime import UTC, date, datetime, time
from decimal import Decimal
from enum import StrEnum
from time import sleep
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Index, Numeric, String, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Ticker(StrEnum):
    BTC = "btc_usd"
    ETH = "eth_usd"


class Base(DeclarativeBase):
    pass


class Price(Base):
    """Одно успешно полученное наблюдение."""

    __tablename__ = "prices"
    __table_args__ = (Index("ix_prices_ticker_timestamp", "ticker", "timestamp"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    observation_id: Mapped[UUID] = mapped_column(
        unique=True, server_default=func.gen_random_uuid()
    )
    ticker: Mapped[str] = mapped_column(String(7))
    price: Mapped[Decimal] = mapped_column(Numeric())
    timestamp: Mapped[int] = mapped_column(BigInteger)


class PriceRepository:
    """Сохраняет и читает наблюдения в переданной сессии."""

    def __init__(self, session: Session):
        self.session = session

    def save(self, ticker: Ticker, price: Decimal, timestamp: int) -> None:
        """Повторяет запись того же наблюдения при временной ошибке PostgreSQL."""
        statement = (
            insert(Price)
            .values(
                observation_id=uuid4(), ticker=ticker, price=price, timestamp=timestamp
            )
            .on_conflict_do_nothing(index_elements=[Price.observation_id])
        )
        for attempt in range(1, 4):
            try:
                self.session.execute(statement)
                self.session.commit()
                return
            except DBAPIError as exc:
                self.session.rollback()
                if attempt == 3 or not _can_retry_write(exc):
                    raise
                delay = 5 * attempt
                logging.getLogger(__name__).warning(
                    "Сбой записи %s, повтор через %s с: %s", ticker, delay, exc.orig
                )
                sleep(delay)

    def history(self, ticker: Ticker, day: date | None = None) -> list[Price]:
        """Возвращает историю в порядке наблюдений, при необходимости за день UTC."""
        query = select(Price).where(Price.ticker == ticker)
        if day is not None:
            start = int(datetime.combine(day, time.min, UTC).timestamp())
            query = query.where(
                Price.timestamp >= start, Price.timestamp < start + 86400
            )
        return list(self.session.scalars(query.order_by(Price.timestamp, Price.id)))

    def latest(self, ticker: Ticker) -> Price | None:
        query = (
            select(Price)
            .where(Price.ticker == ticker)
            .order_by(Price.timestamp.desc(), Price.id.desc())
            .limit(1)
        )
        return self.session.scalar(query)


def _can_retry_write(error: DBAPIError) -> bool:
    if error.connection_invalidated:
        return True
    code = getattr(error.orig, "sqlstate", None)
    if code is None:
        return isinstance(error, OperationalError)
    return code.startswith("08") or code in (
        "40001",
        "40P01",
        "57P01",
        "57P02",
        "57P03",
    )
