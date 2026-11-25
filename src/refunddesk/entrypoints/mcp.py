"""MCP composition root. Business handlers live in adapters/mcp."""
import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

from refunddesk.adapters.mcp.auth import AuthenticatedMcp
from refunddesk.adapters.mcp.server import RefundMcp
from refunddesk.application.mcp_access import McpAccessService
from refunddesk.application.services import RefundService
from refunddesk.db import check_schema, open_engine
from refunddesk.infrastructure.identity import SystemClock
from refunddesk.infrastructure.storage import SqlUnitOfWork
from refunddesk.settings import mcp_token_ttl


@asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    logger = logging.getLogger('refunddesk.mcp')
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        logger.addHandler(logging.StreamHandler())
    engine = open_engine()
    try:
        clock = getattr(app.state, 'clock', SystemClock())
        factory = lambda: SqlUnitOfWork(engine)
        app.state.engine = engine
        app.state.refunds = RefundService(factory, clock)
        app.state.mcp_access = McpAccessService(factory, clock, mcp_token_ttl())
        security = TransportSecuritySettings(enable_dns_rebinding_protection=True,
            allowed_hosts=os.getenv('MCP_ALLOWED_HOSTS', '127.0.0.1:*,localhost:*').split(','),
            allowed_origins=os.getenv('MCP_ALLOWED_ORIGINS',
                'http://127.0.0.1:*,http://localhost:*').split(','))
        transport = RefundMcp(app.state.refunds).server().streamable_http_app(
            stateless_http=True, json_response=True, max_request_body_size=65536,
            transport_security=security)
        app.state.mcp_transport = transport
        async with transport.router.lifespan_context(transport):
            yield
    finally:
        await engine.dispose()


async def live(request: Request) -> JSONResponse:
    return JSONResponse({'status': 'alive'})


async def ready(request: Request) -> JSONResponse:
    try:
        async with asyncio.timeout(5):
            await check_schema(request.app.state.engine)
    except Exception:  # noqa: BLE001 -- protocol boundary must redact unexpected failures
        return JSONResponse({'error': {'code': 'DATABASE_NOT_READY'}}, status_code=503)
    return JSONResponse({'status': 'ready'})


def create_app() -> Starlette:
    return Starlette(lifespan=lifespan, routes=[Route('/health/live', live),
        Route('/health/ready', ready), Mount('/', app=AuthenticatedMcp())])


app = create_app()
