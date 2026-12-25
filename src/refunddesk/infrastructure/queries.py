from collections.abc import Mapping

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


class SqlQueries:
    def __init__(self, connection: AsyncConnection) -> None:
        self.conn = connection

    async def one(self, sql: str, values: Mapping[str, object]) -> dict[str, object] | None:
        row = (await self.conn.execute(text(sql), dict(values))).mappings().first()
        return dict(row) if row else None

    async def many(self, sql: str, values: Mapping[str, object]) -> list[dict[str, object]]:
        return [dict(row) for row in (await self.conn.execute(text(sql), dict(values))).mappings()]

    async def execute(self, sql: str, values: Mapping[str, object]) -> None:
        await self.conn.execute(text(sql), dict(values))
