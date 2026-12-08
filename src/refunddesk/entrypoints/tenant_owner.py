"""Assign the first owner of a pre-registration tenant after operator verification."""

import argparse
import asyncio

from refunddesk.application.members import TenantService
from refunddesk.db import open_engine
from refunddesk.infrastructure.identity import ScryptPasswords, SystemClock
from refunddesk.infrastructure.storage import SqlUnitOfWork


async def assign(tenant: str, user: str) -> None:
    engine = open_engine()
    try:
        service = TenantService(lambda: SqlUnitOfWork(engine), SystemClock(), ScryptPasswords())
        await service.provision_owner(tenant, user)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tenant_id")
    parser.add_argument("user_id")
    args = parser.parse_args()
    asyncio.run(assign(args.tenant_id, args.user_id))
