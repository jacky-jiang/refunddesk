"""Allowlisted correlation fields only; never log arguments or credentials."""
import json
import logging
import re
from uuid import uuid4

from mcp.server.context import ServerRequestContext

from refunddesk.adapters.mcp.context import current

logger = logging.getLogger('refunddesk.mcp')


def correlation(value: object) -> str | None:
    if isinstance(value, (str, int)) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', str(value)):
        return str(value)
    return None


def record(ctx: ServerRequestContext[object], outcome: str) -> None:
    call = current(ctx)
    methods = {'initialize', 'notifications/initialized', 'ping', 'tools/list', 'tools/call',
               'resources/list', 'resources/templates/list', 'resources/read', 'server/discover'}
    meta = ctx.meta or {}
    logger.info(json.dumps({'event': 'mcp.request', 'trace_id': call.trace_id,
        'tool_call_id': correlation(ctx.request_id) or uuid4().hex,
        'agent_run_id': correlation(meta.get('refunddesk/run_id')),
        'method': ctx.method if ctx.method in methods else 'unknown', 'outcome': outcome},
        ensure_ascii=False))
