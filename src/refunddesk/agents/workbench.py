import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from typing import Any

from mcp.types import TextResourceContents
from pydantic import ValidationError

from refunddesk.agents.mcp_client import ClientFailure, ConfirmedOperation, RefundClient, connect
from refunddesk.agents.model import ModelGateway, configured_model

MAX_TOOL_CALLS = 8
RUN_SECONDS = 60

Emit = Callable[[str, dict[str, Any], str], Awaitable[None]]


async def interpret(model: ModelGateway, client: RefundClient, message: str, emit: Emit) -> None:
    calls = 0

    def count_call() -> None:
        nonlocal calls
        if calls >= MAX_TOOL_CALLS:
            raise ClientFailure('TOOL_BUDGET_EXCEEDED')
        calls += 1

    async def read(name: str, arguments: dict[str, object]) -> dict[str, Any]:
        count_call()
        await emit('tool', {'name': name}, 'running')
        result = await client.call_read_once(name, arguments)
        data = result.structured_content
        if result.is_error or not data:
            raise ClientFailure(str((data or {}).get('code', 'UNEXPECTED_RESULT')))
        await emit(name, data, 'running')
        return dict(data)

    for attempt in range(2):
        try:
            intent = await model.choose(message, 'Correct invalid parameters.' if attempt else '')
            if (not intent.target.strip() or intent.action == 'clarify' or
                    (intent.action in {'create', 'cancel'} and not intent.reason.strip())):
                missing = 'target' if not intent.target.strip() else 'reason'
                question = ('请提供订单号或申请编号。' if missing == 'target' else '请补充本次操作的原因。')
                if intent.action == 'clarify':
                    missing, question = 'message', '请描述需要查询、提交或取消的退款操作。'
                await emit('clarify', {'message': question, 'missing': missing}, 'clarification')
                return
            target = intent.target.strip()
            if intent.action in {'cancel', 'status'}:
                result = await read('get_refund_status', {'request_id': target})
                facts = result['request']
                propose = intent.action == 'cancel' and facts['state'] == 'pending'
            else:
                facts = await read('get_order', {'order_no': target})
                propose = False
                if intent.action != 'order':
                    facts = await read('evaluate_refund', {'order_no': target})
                    count_call()
                    version = str(facts['policy_version'])
                    await emit('tool', {'name': 'read_policy'}, 'running')
                    policy = await client.read_policy(version)
                    content = next((c for c in policy.contents if isinstance(c, TextResourceContents)), None)
                    if content is None:
                        raise ClientFailure('UNEXPECTED_RESULT')
                    policy_data = json.loads(content.text)
                    if policy_data.get('version') != version:
                        raise ClientFailure('UNEXPECTED_RESULT')
                    await emit('policy', {'version': version, 'rules': policy_data['rules']}, 'running')
                    propose = intent.action == 'create' and facts['eligible'] is True
            if propose:
                card = {'action': intent.action, 'target': target, 'reason': intent.reason.strip(),
                        'amount_minor': facts['amount_minor'], 'currency': facts['currency']}
                if intent.action == 'create':
                    card['policy_version'] = facts['policy_version']
                await emit('proposal', card, 'confirmation')
            else:
                await emit('finished', {}, 'done')
            return
        except (ValidationError, ClientFailure) as exc:
            if isinstance(exc, ClientFailure) and exc.code != 'INVALID_INPUT':
                raise
            if attempt:
                raise ClientFailure('INVALID_INPUT') from None


def url() -> str:
    return os.getenv('MCP_BASE_URL', 'http://127.0.0.1:8001/mcp')


async def run(token: str, message: str, emit: Emit, run_id: str) -> None:
    try:
        async with asyncio.timeout(RUN_SECONDS), connect(url(), token, run_id=run_id) as client:
            await interpret(configured_model(), client, message, emit)
    except Exception as exc:  # noqa: BLE001 -- model/transport errors must not expose credentials
        code = exc.code if isinstance(exc, ClientFailure) else (
            'TIME_BUDGET_EXCEEDED' if isinstance(exc, TimeoutError) else 'AGENT_UNAVAILABLE')
        await emit('error', {'code': code}, 'failed')


async def submit(token: str, card: dict[str, Any], credential: str, key: str) -> dict[str, Any]:
    create = card['action'] == 'create'
    args = {'order_no' if create else 'request_id': card['target'], 'reason': card['reason']}
    try:
        async with asyncio.timeout(RUN_SECONDS), connect(url(), token, run_id=key) as client:
            result = await client.execute_confirmed_action(
                'create_refund_request' if create else 'cancel_refund_request', args,
                ConfirmedOperation(credential, key))
            if result.is_error or not result.structured_content:
                code = (result.structured_content or {}).get('code', 'TOOL_OUTCOME_UNKNOWN')
                return {'code': 'TOOL_OUTCOME_UNKNOWN' if code in {'SERVICE_UNAVAILABLE', 'INTERNAL_ERROR'} else code}
            return dict(result.structured_content)
    except ClientFailure as exc:
        return {'code': exc.code}
    except Exception:  # noqa: BLE001 -- preserve ambiguous transport outcomes
        return {'code': 'TOOL_OUTCOME_UNKNOWN'}
