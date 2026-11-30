import asyncio
import json
from decimal import Decimal
from functools import partial

import aiohttp

from tracker.storage import Ticker


class DeribitError(Exception):
    """Ответ биржи нельзя сохранить как наблюдение."""


class TemporaryDeribitError(DeribitError):
    """Временный сбой, при котором допустим повтор запроса."""


class DeribitClient:
    """Получает индексную цену через публичный API Deribit."""

    def __init__(self, session: aiohttp.ClientSession, base_url: str):
        self.session = session
        self.base_url = base_url

    async def index_price(self, ticker: Ticker) -> Decimal:
        """Возвращает цену без промежуточного преобразования в float."""
        try:
            async with self.session.get(
                f"{self.base_url}/public/get_index_price",
                params={"index_name": ticker.value},
            ) as response:
                if response.status in (408, 429) or response.status >= 500:
                    raise TemporaryDeribitError(f"HTTP {response.status}")
                if response.status not in (200, 400):
                    raise DeribitError(f"HTTP {response.status}")
                payload = await response.json(
                    loads=partial(json.loads, parse_float=Decimal, parse_int=Decimal)
                )
        except (aiohttp.ContentTypeError, ValueError) as exc:
            raise DeribitError("Некорректный JSON биржи") from exc
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            raise TemporaryDeribitError(
                f"Сбой запроса: {type(exc).__name__}: {exc}"
            ) from exc

        if not isinstance(payload, dict):
            raise DeribitError("Ожидался объект JSON-RPC")
        if "error" in payload:
            error = payload["error"]
            if isinstance(error, dict) and error.get("code") in (
                10028,
                10040,
                10066,
                13028,
                -32603,
            ):
                raise TemporaryDeribitError(f"JSON-RPC: {error}")
            raise DeribitError(f"JSON-RPC: {error}")
        if response.status != 200:
            raise DeribitError(f"HTTP {response.status}")
        result = payload.get("result")
        price = result.get("index_price") if isinstance(result, dict) else None
        if not isinstance(price, Decimal) or not price.is_finite() or price <= 0:
            raise DeribitError("Некорректное значение result.index_price")
        return price
