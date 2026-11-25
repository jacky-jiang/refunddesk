"""Task scheduling only; persistence and payment are injected through the use case."""
import asyncio
from collections.abc import Callable

from refunddesk.application.execution import ExecutionService


async def run(service: ExecutionService, once: bool, retryable: tuple[type[Exception], ...],
              report_failure: Callable[[], None]) -> None:
    while True:
        try:
            worked = await service.once()
        except retryable:
            report_failure()
            if once:
                raise
            await asyncio.sleep(5)
            continue
        if once:
            return
        if not worked:
            await asyncio.sleep(1)
