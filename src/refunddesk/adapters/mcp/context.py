"""Explicit HTTP request state; never connection-global mutable identity."""
from dataclasses import dataclass
from typing import cast

from mcp.server.context import ServerRequestContext
from starlette.requests import Request

from refunddesk.application.mcp_access import McpPrincipal


@dataclass(frozen=True)
class CallContext:
    principal: McpPrincipal
    trace_id: str


def current(ctx: ServerRequestContext[object]) -> CallContext:
    request = ctx.request
    if not isinstance(request, Request):
        raise TypeError('MCP requires authenticated HTTP request context')
    return cast(CallContext, request.state.mcp_call)
