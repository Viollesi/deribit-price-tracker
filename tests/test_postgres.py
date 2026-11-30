import os
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from tracker.config import Settings
from tracker.storage import PriceRepository, Ticker


@pytest.mark.skipif(
    os.getenv("TEST_POSTGRES") != "1", reason="Требуется TEST_POSTGRES=1 и PostgreSQL"
)
def test_migration_and_repository_on_postgres(monkeypatch):
    engine = create_engine(Settings.from_env().database_url)
    schema = "test_" + uuid4().hex
    with engine.connect() as connection, connection.begin() as transaction:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
        connection.execute(text(f"SET LOCAL search_path TO {schema}"))
        config = Config("alembic.ini")
        config.attributes["connection"] = connection
        command.upgrade(config, "0001_prices")
        connection.execute(
            text(
                "INSERT INTO prices (ticker, price, timestamp) VALUES "
                "('eth_usd', 41, 1), ('eth_usd', 41, 1)"
            )
        )
        command.upgrade(config, "head")
        old_ids = connection.scalars(text("SELECT observation_id FROM prices")).all()
        assert len(set(old_ids)) == 2 and None not in old_ids
        indexes = inspect(connection).get_indexes("prices", schema=schema)
        assert ["ticker", "timestamp"] in [index["column_names"] for index in indexes]

        price = Decimal("96123.12345678901234567890")
        midnight = 1795996800
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            repository = PriceRepository(session)
            for timestamp in (midnight, midnight - 1, midnight, midnight + 86400):
                repository.save(Ticker.BTC, price, timestamp)
            repository.save(Ticker.ETH, Decimal(42), midnight + 90000)
            history = repository.history(Ticker.BTC)
            assert len(history) == 4
            assert all(row.price.as_tuple() == price.as_tuple() for row in history)
            assert repository.latest(Ticker.BTC).id == history[-1].id
            day = repository.history(Ticker.BTC, date(2026, 11, 30))
            assert [row.id for row in day] == [history[1].id, history[2].id]
            assert day[0].id < day[1].id
            commit = session.commit

            def lose_first_ack():
                commit()
                monkeypatch.setattr(session, "commit", commit)
                raise OperationalError(
                    None, None, OSError("lost commit acknowledgement")
                )

            monkeypatch.setattr(session, "commit", lose_first_ack)
            monkeypatch.setattr("tracker.storage.sleep", lambda delay: None)
            repository.save(Ticker.BTC, price, midnight)
            assert len(repository.history(Ticker.BTC)) == 5
        transaction.rollback()
    engine.dispose()
