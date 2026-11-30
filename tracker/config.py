import os
from dataclasses import dataclass

from sqlalchemy import URL


@dataclass(frozen=True)
class Settings:
    """Настройки подключений одного процесса."""

    database_url: URL
    deribit_base_url: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=URL.create(
                "postgresql+psycopg",
                username=os.environ["POSTGRES_USER"],
                password=os.environ["POSTGRES_PASSWORD"],
                host=os.getenv("POSTGRES_HOST", "db"),
                port=int(os.getenv("POSTGRES_PORT", "5432")),
                database=os.environ["POSTGRES_DB"],
            ),
            deribit_base_url=os.getenv(
                "DERIBIT_BASE_URL", "https://www.deribit.com/api/v2"
            ).rstrip("/"),
        )
