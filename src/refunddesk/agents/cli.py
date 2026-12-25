"""Human-operated demonstration; no model can mint confirmation credentials."""
import asyncio
import getpass
import json
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from refunddesk.agents.mcp_client import ClientFailure, ConfirmedOperation, connect


async def demonstrate(api_url: str, mcp_url: str, connect_timeout: float, call_timeout: float) -> None:
    parsed = urlsplit(api_url)
    if (parsed.scheme not in {'http', 'https'} or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or (parsed.scheme == 'http' and parsed.hostname not in {'127.0.0.1', 'localhost', '::1'})):
        raise ClientFailure('UNSAFE_API_URL')
    user, tenant = input('用户ID: ').strip(), input('租户ID: ').strip()
    password = getpass.getpass('密码: ')
    async with httpx.AsyncClient(base_url=api_url, timeout=10, trust_env=False) as http:
        response = await http.post('/api/auth/login', json={'user_id': user, 'tenant_id': tenant,
            'password': password}, headers={'X-CSRF-Protection': '1'})
        response.raise_for_status()
        headers = {'X-CSRF-Token': response.json()['csrf_token']}
        try:
            response = await http.post('/api/auth/mcp-token', headers=headers)
            response.raise_for_status()
            async with connect(mcp_url, response.json()['access_token'],
                    connect_timeout=connect_timeout, call_timeout=call_timeout) as client:
                print('工具:', [t.name for t in (await client.list_tools()).tools])
                print('资源:', (await client.list_resources()).model_dump_json(by_alias=True))
                print('模板:', (await client.list_resource_templates()).model_dump_json(by_alias=True))
                print('政策:', (await client.read_policy()).model_dump_json(by_alias=True))
                action = input('操作 create 或 cancel: ').strip()
                if action not in {'create', 'cancel'}:
                    raise ClientFailure('INVALID_ACTION')
                target = input('订单号: ' if action == 'create' else '申请ID: ').strip()
                reason = input('原因: ').strip()
                name = 'get_order' if action == 'create' else 'get_refund_status'
                arguments: dict[str, object] = {'order_no': target} if action == 'create' else {'request_id': target}
                detail = await client.call_read_tool(name, arguments)
                print(detail.model_dump_json(by_alias=True))
                if detail.is_error:
                    return
                if action == 'create':
                    evaluation = await client.call_read_tool('evaluate_refund', arguments)
                    print(evaluation.model_dump_json(by_alias=True))
                    if evaluation.is_error or not evaluation.structured_content:
                        return
                    version = evaluation.structured_content['policy_version']
                    print((await client.read_policy(str(version))).model_dump_json(by_alias=True))
                print('待确认:', json.dumps({'action': action, 'target': target, 'reason': reason},
                                          ensure_ascii=False))
                if input('已核对上述金额和政策，确认提交？输入 YES: ') != 'YES':
                    return
                response = await http.post('/api/action-confirmations', headers=headers,
                    json={'action': action, 'target': target, 'reason': reason})
                response.raise_for_status()
                snapshot = response.json()
                print('服务端绑定快照:', json.dumps(snapshot['confirmed_action'], ensure_ascii=False))
                if input('确认快照与本人意图一致并执行？输入 YES: ') != 'YES':
                    return
                operation = ConfirmedOperation(snapshot['confirmation_id'], str(uuid4()))
                tool = 'create_refund_request' if action == 'create' else 'cancel_refund_request'
                arguments['reason'] = reason
                while True:
                    try:
                        result = await client.execute_confirmed_action(tool, arguments, operation)
                        break
                    except ClientFailure as exc:
                        print(exc.code, '原幂等键:', operation.idempotency_key)
                        if exc.code != 'TOOL_OUTCOME_UNKNOWN' or input('使用原操作重试？YES: ') != 'YES':
                            return
                print(result.model_dump_json(by_alias=True))
                if not result.is_error and result.structured_content:
                    request_id = result.structured_content['request_id']
                    print((await client.call_read_tool('get_refund_status',
                        {'request_id': request_id})).model_dump_json(by_alias=True))
        finally:
            await http.post('/api/auth/logout', headers=headers)


def run(api_url: str, mcp_url: str, connect_timeout: float, call_timeout: float) -> None:
    try:
        asyncio.run(demonstrate(api_url, mcp_url, connect_timeout, call_timeout))
    except (Exception, KeyboardInterrupt):  # noqa: BLE001 -- CLI must not print credential-bearing traces
        print('演示中止。请查询申请状态；未知结果不得换键重建申请。')
        raise SystemExit(1) from None
