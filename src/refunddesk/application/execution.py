"""Execution use case coordinating atomic persistence and external payment I/O."""
import asyncio
from typing import Protocol

from refunddesk.application.execution_types import JobRow, PaymentRequest, PaymentResult


class ExecutionPort(Protocol):
    async def claim(self) -> JobRow | None: ...
    async def prepare(self, job: JobRow) -> PaymentRequest | None: ...
    async def heartbeat(self, job: JobRow) -> None: ...
    async def payment(self, payload: PaymentRequest, manual: bool) -> PaymentResult | None: ...
    async def finish(self, job: JobRow, result: PaymentResult | None) -> None: ...


class ExecutionService:
    def __init__(self, port: ExecutionPort) -> None:
        self.port = port

    async def once(self) -> bool:
        job = await self.port.claim()
        if job is None:
            return False
        payload = await self.port.prepare(job)
        if payload is None:
            return True
        heartbeat = asyncio.create_task(self.port.heartbeat(job))
        try:
            result = await self.port.payment(payload, job['manual_query'])
        finally:
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)
        await self.port.finish(job, result)
        return True
