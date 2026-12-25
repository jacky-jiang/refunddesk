"""Official MCP client with separate trusted write metadata and bounded retries."""
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import cast
from urllib.parse import quote, urlsplit

import httpx2
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

READ_TOOLS = frozenset({'get_order', 'evaluate_refund', 'get_refund_status'})
WRITE_TOOLS = frozenset({'create_refund_request', 'cancel_refund_request'})


class ClientFailure(Exception):
    """Safe client error; unknown write outcomes must retain the original operation."""
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ConfirmedOperation:
    confirmation_id: str
    idempotency_key: str


class RefundClient:
    def __init__(self, session: ClientSession, timeout: float, run_id: str | None = None) -> None:
        self.session, self.timeout, self.run_id = session, timeout, run_id

    async def list_tools(self) -> types.ListToolsResult:
        return await self.session.list_tools()

    async def list_resources(self) -> types.ListResourcesResult:
        return await self.session.list_resources()

    async def list_resource_templates(self) -> types.ListResourceTemplatesResult:
        return await self.session.list_resource_templates()

    async def read_policy(self, version: str | None = None) -> types.ReadResourceResult:
        uri = ('refund-policy://current' if version is None
               else 'refund-policy://versions/' + quote(version, safe=''))
        return await self.session.read_resource(uri)

    async def call_read_once(self, name: str, arguments: dict[str, object]) -> types.CallToolResult:
        if name not in READ_TOOLS:
            raise ClientFailure('TOOL_NOT_ALLOWED')
        return await self._call(name, arguments)

    async def call_read_tool(self, name: str, arguments: dict[str, object]) -> types.CallToolResult:
        if name not in READ_TOOLS:
            raise ClientFailure('TOOL_NOT_ALLOWED')
        for attempt in range(2):
            try:
                result = await self._call(name, arguments)
            except ClientFailure as exc:
                if exc.code != 'TOOL_OUTCOME_UNKNOWN' or attempt:
                    raise
            else:
                if (attempt == 0 and result.is_error and result.structured_content
                        and result.structured_content.get('retryable') is True):
                    continue
                return result
        raise ClientFailure('TOOL_OUTCOME_UNKNOWN')

    async def execute_confirmed_action(self, name: str, arguments: dict[str, object],
                                       operation: ConfirmedOperation) -> types.CallToolResult:
        if name not in WRITE_TOOLS:
            raise ClientFailure('TOOL_NOT_ALLOWED')
        # No automatic retry, new key, confirmation acquisition, or model-supplied metadata.
        return await self._call(name, arguments, operation)

    async def _call(self, name: str, arguments: dict[str, object],
                    operation: ConfirmedOperation | None = None) -> types.CallToolResult:
        meta: types.RequestParamsMeta | None = None
        if operation is not None:
            meta = cast(types.RequestParamsMeta, {'refunddesk/operation': {'confirmation_id': operation.confirmation_id,
                                             'idempotency_key': operation.idempotency_key}})
        if self.run_id:
            meta = cast(types.RequestParamsMeta, {**(meta or {}), 'refunddesk/run_id': self.run_id})
        try:
            async with asyncio.timeout(self.timeout):
                result = await self.session.call_tool(name, arguments,
                    read_timeout_seconds=self.timeout, meta=meta)
        except MCPError as exc:
            raise classify_error(exc) from None
        except (TimeoutError, OSError, httpx2.TransportError):
            raise ClientFailure('TOOL_OUTCOME_UNKNOWN') from None
        if not isinstance(result, types.CallToolResult):
            raise ClientFailure('UNEXPECTED_RESULT')
        return result


@asynccontextmanager
async def connect(url: str, token: str, *, connect_timeout: float = 3,
                  call_timeout: float = 10, run_id: str | None = None) -> AsyncIterator[RefundClient]:
    parsed = urlsplit(url)
    if (parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.scheme not in {'http', 'https'} or not parsed.hostname
            or (parsed.scheme == 'http' and parsed.hostname not in {'127.0.0.1', 'localhost', '::1'})):
        raise ClientFailure('UNSAFE_MCP_URL')
    if not 0 < connect_timeout <= 60 or not 0 < call_timeout <= 60:
        raise ClientFailure('INVALID_TIMEOUT')
    async with httpx2.AsyncClient(headers={'Authorization': 'Bearer ' + token},
            timeout=httpx2.Timeout(call_timeout, connect=connect_timeout), trust_env=False) as http:
        try:
            async with (
                streamable_http_client(url, http_client=http) as (reader, writer),
                ClientSession(reader, writer, read_timeout_seconds=call_timeout) as session,
            ):
                await session.initialize()
                yield RefundClient(session, call_timeout, run_id)
        except* MCPError as group:
            raise classify_error(first_mcp_error(group)) from None
        except* ClientFailure as group:
            raise first_client_error(group) from None
        except* (httpx2.TransportError, TimeoutError, OSError):
            raise ClientFailure('TOOL_OUTCOME_UNKNOWN') from None


def classify_error(exc: MCPError) -> ClientFailure:
    if exc.code in {types.INVALID_PARAMS, types.INVALID_REQUEST, types.METHOD_NOT_FOUND}:
        return ClientFailure('INVALID_INPUT')
    if exc.code == -32040:
        return ClientFailure('UNAUTHENTICATED')
    if exc.code == -32043:
        return ClientFailure('FORBIDDEN')
    if exc.code in {types.CONNECTION_CLOSED, types.REQUEST_TIMEOUT,
                    types.PARSE_ERROR, types.INTERNAL_ERROR, -32053}:
        return ClientFailure('TOOL_OUTCOME_UNKNOWN')
    return ClientFailure('MCP_REQUEST_FAILED')


def first_mcp_error(group: BaseExceptionGroup[MCPError]) -> MCPError:
    first = group.exceptions[0]
    return first_mcp_error(first) if isinstance(first, BaseExceptionGroup) else first


def first_client_error(group: BaseExceptionGroup[ClientFailure]) -> ClientFailure:
    first = group.exceptions[0]
    return first_client_error(first) if isinstance(first, BaseExceptionGroup) else first
