from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from tracker.config import Settings
from tracker.storage import Base


def migrate(connection):
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(url=Settings.from_env().database_url, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
elif "connection" in context.config.attributes:
    migrate(context.config.attributes["connection"])
else:
    engine = create_engine(Settings.from_env().database_url, poolclass=NullPool)
    with engine.begin() as connection:
        migrate(connection)
    engine.dispose()
