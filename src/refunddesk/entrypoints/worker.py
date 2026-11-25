import argparse
import asyncio

from sqlalchemy.exc import SQLAlchemyError

from refunddesk.application.execution import ExecutionService
from refunddesk.db import check_schema, open_engine
from refunddesk.events import event
from refunddesk.infrastructure.execution import SqlExecution
from refunddesk.workers.execution import run as run_worker


async def run(check: bool, once: bool = False) -> None:
    engine = open_engine()
    try:
        await check_schema(engine)
        event('worker.ready')
        if check:
            return
        await run_worker(ExecutionService(SqlExecution(engine)), once,
            (SQLAlchemyError, OSError), lambda: event('worker.database_unavailable'))
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='verify schema and exit')
    parser.add_argument('--once', action='store_true', help='process at most one job')
    args = parser.parse_args()
    asyncio.run(run(args.check, args.once))
