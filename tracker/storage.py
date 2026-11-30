from datetime import UTC, date, datetime, time
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import BigInteger, Index, Numeric, String, select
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
    ticker: Mapped[str] = mapped_column(String(7))
    price: Mapped[Decimal] = mapped_column(Numeric())
    timestamp: Mapped[int] = mapped_column(BigInteger)


class PriceRepository:
    """Сохраняет и читает наблюдения в переданной сессии."""

    def __init__(self, session: Session):
        self.session = session

    def save(self, ticker: Ticker, price: Decimal, timestamp: int) -> None:
        self.session.add(Price(ticker=ticker, price=price, timestamp=timestamp))
        self.session.commit()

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
