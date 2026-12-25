"""Request-level authentication before MCP dispatch, including discovery."""
import json
from uuid import uuid4

from mcp import types
from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Message, Receive, Scope, Send

from refunddesk.adapters.mcp.context import CallContext
from refunddesk.adapters.mcp.server import TOOL_SCOPES
from refunddesk.application.mcp_access import McpAccessService
from refunddesk.application.services import BusinessError, RefundService

MAX_BODY = 65536


class AuthenticatedMcp:
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope, receive)
        trace = uuid4().hex
        headers = {'Cache-Control': 'no-store', 'X-Request-ID': trace}
        app = scope['app']
        access: McpAccessService = app.state.mcp_access
        refunds: RefundService = app.state.refunds
        principal = None
        try:
            authorization = request.headers.getlist('authorization')
            if len(authorization) != 1:
                raise BusinessError('UNAUTHENTICATED')
            scheme, _, token = authorization[0].partition(' ')
            if scheme.lower() != 'bearer' or not token:
                raise BusinessError('UNAUTHENTICATED')
            principal = await access.authenticate(token)
            principal.require('refund:read')
            body = b''
            if scope['method'] == 'POST':
                async for chunk in request.stream():
                    body += chunk
                    if len(body) > MAX_BODY:
                        await JSONResponse({'error': {'code': 'REQUEST_TOO_LARGE', 'trace_id': trace}},
                            status_code=413, headers=headers)(scope, receive, send)
                        return
                try:
                    message = json.loads(body)
                    if not isinstance(message, dict):
                        raise TypeError
                    model = types.JSONRPCRequest if 'id' in message else types.JSONRPCNotification
                    model.model_validate(message)
                except (ValueError, TypeError, ValidationError):
                    await JSONResponse({'error': {'code': 'INVALID_INPUT', 'trace_id': trace}},
                        status_code=400, headers=headers)(scope, receive, send)
                    return
                params = message.get('params')
                if message.get('method') == 'tools/call' and isinstance(params, dict):
                    name = params.get('name')
                    if isinstance(name, str) and name in TOOL_SCOPES:
                        principal.require(TOOL_SCOPES[name])
            scope.setdefault('state', {})['mcp_call'] = CallContext(principal, trace)
        except BusinessError as exc:
            status = 401 if exc.code == 'UNAUTHENTICATED' else 403
            code = exc.code
            try:
                await refunds.security(code, trace, principal.actor if principal else None)
            except Exception:  # noqa: BLE001 -- protocol boundary must redact unexpected failures
                status, code = 503, 'SERVICE_UNAVAILABLE'
            if status == 401:
                headers['WWW-Authenticate'] = 'Bearer realm="refunddesk-mcp"'
            await JSONResponse({'jsonrpc': '2.0', 'id': None, 'error': {
                'code': {401: -32040, 403: -32043, 503: -32053}[status],
                'message': code, 'data': {'trace_id': trace}}},
                status_code=status, headers=headers)(scope, receive, send)
            return
        except Exception:  # noqa: BLE001 -- protocol boundary must redact unexpected failures
            await JSONResponse({'jsonrpc': '2.0', 'id': None, 'error': {
                'code': -32053, 'message': 'SERVICE_UNAVAILABLE', 'data': {'trace_id': trace}}},
                status_code=503, headers=headers)(scope, receive, send)
            return

        sent = False

        async def replay() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {'type': 'http.request', 'body': body, 'more_body': False}
            return await receive()

        async def respond(message: Message) -> None:
            if message['type'] == 'http.response.start':
                existing = list(message.get('headers', []))
                existing.extend([(b'cache-control', b'no-store'), (b'x-request-id', trace.encode())])
                message['headers'] = existing
            await send(message)

        await app.state.mcp_transport(scope, replay, respond)
