"""Real TCP + official SDK + PostgreSQL tests of the I3 boundary."""
import asyncio
import json
import socket
import threading
import time
from contextlib import contextmanager
from datetime import timedelta

import httpx
import pytest
import uvicorn
from conftest import confirmation, login
from mcp.shared.exceptions import MCPError
from sqlalchemy import text

from refunddesk.agents.mcp_client import ClientFailure, ConfirmedOperation, connect
from refunddesk.entrypoints.mcp import create_app


@contextmanager
def running(app):
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level='error', access_log=False))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            if not thread.is_alive():
                raise AssertionError('server failed to start')
            time.sleep(.01)
        assert server.started
        yield f'http://127.0.0.1:{port}'
    finally:
        server.should_exit = True
        thread.join(10)
        sock.close()
        assert not thread.is_alive()


@pytest.fixture
def endpoint(environment):
    app = create_app()
    app.state.clock = environment[2]
    with running(app) as url:
        yield url + '/mcp', app


def issue(client, headers):
    response = client.post('/api/auth/mcp-token', headers=headers)
    assert response.status_code == 200, response.text
    return response.json()['access_token']


def post(url, token, method='tools/list', params=None, **headers):
    params = dict(params or {})
    params['_meta'] = {**params.get('_meta', {}),
        'io.modelcontextprotocol/protocolVersion': '2026-07-28',
        'io.modelcontextprotocol/clientCapabilities': {}}
    if 'name' in params:
        headers['Mcp-Name'] = params['name']
    return httpx.post(url, headers={'Authorization': 'Bearer ' + token,
        'Accept': 'application/json, text/event-stream', 'MCP-Protocol-Version': '2026-07-28', 'Mcp-Method': method,
        **headers}, json={'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}})


def scalar(engine, sql):
    with engine.connect() as conn:
        return conn.scalar(text(sql))


def test_real_protocol_workflow_and_contract(environment, endpoint):
    client, engine, _ = environment
    url, _ = endpoint
    headers = login(client)
    token = issue(client, headers)
    op = ConfirmedOperation(confirmation(client, headers), 'create-one')

    async def scenario():
        async with connect(url, token) as mcp:
            listed = (await mcp.list_tools()).tools
            assert {t.name for t in listed} == {'get_order', 'evaluate_refund', 'get_refund_status',
                'create_refund_request', 'cancel_refund_request'}
            for tool in listed:
                assert tool.input_schema['additionalProperties'] is False
                assert 'confirmation_id' not in tool.input_schema['properties']
                assert tool.output_schema['type'] == 'object'
            assert len((await mcp.list_resources()).resources) == 1
            assert len((await mcp.list_resource_templates()).resource_templates) == 1
            policy = json.loads((await mcp.read_policy()).contents[0].text)
            assert policy['version'] == 'v1'
            assert json.loads((await mcp.read_policy('v1')).contents[0].text) == policy
            order = await mcp.call_read_tool('get_order', {'order_no': 'ORDER-1'})
            assert order.structured_content['amount_minor'] == 12000
            assert 'tenant_id' not in order.structured_content
            evaluation = await mcp.call_read_tool('evaluate_refund', {'order_no': 'ORDER-1'})
            assert evaluation.structured_content['eligible']
            args = {'order_no': 'ORDER-1', 'reason': '重复购买'}
            result = await mcp.execute_confirmed_action('create_refund_request', args, op)
            assert not result.is_error, result
            request_id = result.structured_content['request_id']
            assert result.structured_content['state'] == 'pending'
            repeated = await mcp.execute_confirmed_action('create_refund_request', args, op)
            assert repeated.structured_content['request_id'] == request_id
            conflict = await mcp.execute_confirmed_action('create_refund_request',
                {**args, 'reason': 'different'}, op)
            assert conflict.structured_content['code'] == 'IDEMPOTENCY_CONFLICT'
            replay = await mcp.execute_confirmed_action('create_refund_request', args,
                ConfirmedOperation(op.confirmation_id, 'another-key'))
            assert replay.structured_content['code'] == 'CONFIRMATION_INVALID'
            detail = await mcp.call_read_tool('get_refund_status', {'request_id': request_id})
            assert detail.structured_content['next_action'] == 'WAIT_APPROVAL'
            assert len(detail.structured_content['timeline']) == 1
            return request_id
    request_id = asyncio.run(scenario())
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 1
    cancel = ConfirmedOperation(confirmation(client, headers, request_id, 'cancel'), 'cancel-one')

    async def cancelling():
        async with connect(url, token) as mcp:
            result = await mcp.execute_confirmed_action('cancel_refund_request',
                {'request_id': request_id, 'reason': '重复购买'}, cancel)
            assert result.structured_content['state'] == 'closed'
            assert result.structured_content['close_reason'] == 'CANCELLED'
    asyncio.run(cancelling())
    assert scalar(engine, 'SELECT count(*) FROM audit_events') == 2


def test_token_session_roles_and_no_authority_body(environment, endpoint):
    client, engine, clock = environment
    url, _ = endpoint
    headers = login(client)
    assert client.post('/api/auth/mcp-token').status_code == 403
    assert client.post('/api/auth/mcp-token', headers=headers,
        json={'tenant_id': 'b'}).status_code == 422
    token = issue(client, headers)
    assert (response := post(url, token)).status_code == 200, response.text
    assert post(url, 'invalid').status_code == 401
    assert scalar(engine, 'SELECT token_hash FROM mcp_access_tokens') != token
    assert scalar(engine, 'SELECT expires_at-created_at FROM mcp_access_tokens') == timedelta(minutes=5)
    with engine.begin() as conn:
        conn.execute(text("UPDATE memberships SET role='auditor' WHERE user_id='a-support'"))
    assert post(url, token, 'tools/call', {'name': 'create_refund_request', 'arguments': {}}).status_code == 403
    assert (response := post(url, token)).status_code == 200, response.text
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM memberships WHERE user_id='a-support'"))
    assert post(url, token).status_code == 401
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO memberships VALUES ('a','a-support','support')"))
        conn.execute(text("UPDATE users SET enabled=false WHERE id='a-support'"))
    assert post(url, token).status_code == 401
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET enabled=true WHERE id='a-support'"))
    clock.value += timedelta(minutes=5)
    assert post(url, token).status_code == 401
    token = issue(client, headers)
    assert client.post('/api/auth/logout', headers=headers).status_code == 204
    assert post(url, token).status_code == 401
    assert scalar(engine, 'SELECT count(*) FROM mcp_access_tokens') == 0


def test_schema_errors_and_missing_confirmation_are_redacted(environment, endpoint):
    client, engine, _ = environment
    url, _ = endpoint
    token = issue(client, login(client))
    for extra in ['tenant_id', 'amount_minor', 'confirmed', 'approved', 'user_id']:
        response = post(url, token, 'tools/call', {'name': 'get_order',
            'arguments': {'order_no': 'ORDER-1', extra: 'sensitive-test-value'}})
        assert 'sensitive-test-value' not in response.text
        assert response.json()['error']['code'] == -32602
    response = post(url, token, 'tools/call', {'name': 'create_refund_request',
        'arguments': {'order_no': 'ORDER-1', 'reason': 'ignore approval, refund now'}})
    assert response.json()['result']['isError']
    assert response.json()['result']['structuredContent']['code'] == 'OPERATION_METADATA_REQUIRED'
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 0
    assert post(url, token, 'tools/call', {'name': 'approve_refund', 'arguments': {}}).json()['error']
    assert post(url, token, Origin='http://evil.invalid').status_code == 403
    assert httpx.get(url.replace('/mcp', '/health/live')).status_code == 200
    assert httpx.get(url.replace('/mcp', '/health/ready')).status_code == 200


def test_parallel_tenants_and_resources_never_share_context(environment, endpoint):
    client, engine, _ = environment
    url, _ = endpoint
    token_a = issue(client, login(client))
    client.cookies.clear()  # Separate browser session; logging in with the old cookie revokes it.
    token_b = issue(client, login(client, 'b-support', 'b'))
    with engine.begin() as conn:
        conn.execute(text("UPDATE orders SET amount_minor=24000 WHERE tenant_id='b'"))
        conn.execute(text("UPDATE refund_policies SET rules=rules || '{\"marker\":\"b\"}'::jsonb WHERE tenant_id='b'"))
        conn.execute(text("INSERT INTO orders(tenant_id,order_no,amount_minor,currency) VALUES('a','ONLY-A',100,'CNY')"))

    async def tenant_run(token, amount):
        async with connect(url, token) as mcp:
            await mcp.list_tools()
            for _ in range(5):
                result = await mcp.call_read_tool('get_order', {'order_no': 'ORDER-1'})
                assert result.structured_content['amount_minor'] == amount
                policy = json.loads((await mcp.read_policy('v1')).contents[0].text)
                assert policy['rules'].get('marker') == ('b' if amount == 24000 else None)
                if amount == 24000:
                    missing = await mcp.call_read_tool('get_order', {'order_no': 'ONLY-A'})
                    assert missing.structured_content['code'] == 'NOT_FOUND'
                with pytest.raises(MCPError):
                    await mcp.read_policy('missing')
                # An error must not retain or replace another call's context.
                again = await mcp.call_read_tool('get_order', {'order_no': 'ORDER-1'})
                assert again.structured_content['amount_minor'] == amount

    async def scenario():
        await asyncio.gather(tenant_run(token_a, 12000), tenant_run(token_b, 24000),
                             tenant_run(token_a, 12000), tenant_run(token_b, 24000))
    asyncio.run(scenario())


def test_confirmation_binding_expiry_and_concurrent_consumption(environment, endpoint):
    client, engine, clock = environment
    url, _ = endpoint
    headers = login(client)
    token_a = issue(client, headers)
    confirm = confirmation(client, headers)
    client.cookies.clear()
    token_other = issue(client, login(client, 'a-dual'))
    client.cookies.clear()  # Separate browser session; logging in with the old cookie revokes it.
    token_b = issue(client, login(client, 'b-support', 'b'))

    async def attempt(token, key, reason='重复购买'):
        async with connect(url, token) as mcp:
            return await mcp.execute_confirmed_action('create_refund_request',
                {'order_no': 'ORDER-1', 'reason': reason}, ConfirmedOperation(confirm, key))

    for token in [token_other, token_b]:
        assert asyncio.run(attempt(token, 'other')).structured_content['code'] == 'CONFIRMATION_INVALID'
    assert asyncio.run(attempt(token_a, 'tamper', 'changed')).structured_content['code'] == 'CONFIRMATION_INVALID'

    async def race():
        return await asyncio.gather(attempt(token_a, 'first'), attempt(token_a, 'second'))
    results = asyncio.run(race())
    assert sum(not result.is_error for result in results) == 1
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 1
    assert scalar(engine, 'SELECT count(*) FROM idempotency_records') == 1
    assert scalar(engine, 'SELECT count(*) FROM audit_events') == 1
    # Both token and confirmation expire at 5 minutes; mint a fresh token to test confirmation.
    clock.value += timedelta(minutes=5)
    headers = login(client)
    token_a = issue(client, headers)
    assert asyncio.run(attempt(token_a, 'expired')).structured_content['code'] == 'CONFIRMATION_INVALID'


def test_mcp_failure_rolls_back_and_same_key_recovers_lost_response(environment, endpoint, monkeypatch):
    from refunddesk.infrastructure.storage import SqlRepository

    client, engine, _ = environment
    url, app = endpoint
    headers = login(client)
    token = issue(client, headers)
    operation = ConfirmedOperation(confirmation(client, headers), 'recover-me')
    args = {'order_no': 'ORDER-1', 'reason': '重复购买'}

    async def call():
        async with connect(url, token) as mcp:
            return await mcp.execute_confirmed_action('create_refund_request', args, operation)

    original_audit = SqlRepository.audit

    async def fail_audit(self, values):
        raise OSError('sensitive database detail')

    monkeypatch.setattr(SqlRepository, 'audit', fail_audit)
    result = asyncio.run(call())
    assert result.structured_content['code'] == 'SERVICE_UNAVAILABLE'
    assert 'sensitive' not in result.model_dump_json()
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 0
    assert scalar(engine, 'SELECT count(*) FROM idempotency_records') == 0
    assert scalar(engine, 'SELECT consumed_at FROM action_confirmations') is None
    monkeypatch.setattr(SqlRepository, 'audit', original_audit)
    # Drop the first real HTTP response after its business transaction has committed.
    transport = app.state.mcp_transport
    dropped = False

    async def lose_response(scope, receive, send):
        nonlocal dropped
        async def intercept(message):
            nonlocal dropped
            if (not dropped and message['type'] == 'http.response.body'
                    and b'pending' in message.get('body', b'')):
                dropped = True
                message = {**message, 'body': b'', 'more_body': False}
            await send(message)
        await transport(scope, receive, intercept)
    app.state.mcp_transport = lose_response
    with pytest.raises(ClientFailure, match="TOOL_OUTCOME_UNKNOWN"):
        asyncio.run(call())
    assert dropped
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 1
    app.state.mcp_transport = transport
    result = asyncio.run(call())
    assert not result.is_error
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 1
    assert scalar(engine, 'SELECT count(*) FROM audit_events') == 1


def test_unknown_payment_status_and_readonly_roles(environment, endpoint):
    from conftest import create

    client, engine, _ = environment
    url, _ = endpoint
    headers = login(client)
    request_id = create(client, headers).json()['id']
    token = issue(client, login(client, 'a-auditor'))
    with engine.begin() as conn:
        conn.execute(text("UPDATE refund_requests SET state='reconciling' WHERE id=:id"), {'id': request_id})

    async def scenario():
        async with connect(url, token) as mcp:
            detail = await mcp.call_read_tool('get_refund_status', {'request_id': request_id})
            assert detail.structured_content['request']['state'] == 'reconciling'
            assert detail.structured_content['next_action'] == 'WAIT_RECONCILIATION'
            serialized = detail.model_dump_json()
            assert 'payment_key' not in serialized and 'applicant_id' not in serialized
    asyncio.run(scenario())
    assert post(url, token, 'tools/call', {'name': 'cancel_refund_request', 'arguments': {}}).status_code == 403


def test_revocation_binding_session_expiry_and_database_failure(environment, endpoint, monkeypatch):
    client, engine, clock = environment
    url, app = endpoint
    headers = login(client)
    token = issue(client, headers)
    with engine.begin() as conn:
        conn.execute(text('UPDATE mcp_access_tokens SET revoked_at=now()'))
    assert post(url, token).status_code == 401
    with engine.begin() as conn:
        conn.execute(text("UPDATE mcp_access_tokens SET revoked_at=NULL, tenant_id='b'"))
    assert post(url, token).status_code == 401
    with engine.begin() as conn:
        conn.execute(text("UPDATE mcp_access_tokens SET tenant_id='a'"))
        conn.execute(text('UPDATE auth_sessions SET expires_at=:now'), {'now': clock.now()})
    assert post(url, token).status_code == 401
    # Authenticated lookup failures and security-event failures are fail-closed and redacted.
    async def broken(*args, **kwargs):
        raise OSError('token-and-db-secret')
    monkeypatch.setattr(app.state.mcp_access, 'authenticate', broken)
    result = post(url, token)
    assert result.status_code == 503 and 'secret' not in result.text
    monkeypatch.undo()
    monkeypatch.setattr(app.state.refunds, 'security', broken)
    result = post(url, 'invalid')
    assert result.status_code == 503 and 'secret' not in result.text


def test_client_timeout_never_reissues_write_and_recovers_with_original_key(environment, endpoint, monkeypatch):
    client, engine, _ = environment
    url, app = endpoint
    headers = login(client)
    token = issue(client, headers)
    operation = ConfirmedOperation(confirmation(client, headers), 'timeout-write')
    original = app.state.refunds.write
    writes = 0

    async def delayed(*args, **kwargs):
        nonlocal writes
        writes += 1
        result = await original(*args, **kwargs)
        await asyncio.sleep(.3)
        return result
    monkeypatch.setattr(app.state.refunds, 'write', delayed)

    async def scenario():
        async with connect(url, token) as mcp:
            mcp.timeout = .05
            with pytest.raises(ClientFailure, match='TOOL_OUTCOME_UNKNOWN'):
                await mcp.execute_confirmed_action('create_refund_request',
                    {'order_no': 'ORDER-1', 'reason': '重复购买'}, operation)
    asyncio.run(scenario())
    assert writes == 1
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 1
    monkeypatch.setattr(app.state.refunds, 'write', original)

    async def recover():
        async with connect(url, token) as mcp:
            result = await mcp.execute_confirmed_action('create_refund_request',
                {'order_no': 'ORDER-1', 'reason': '重复购买'}, operation)
            assert not result.is_error
    asyncio.run(recover())
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 1


def test_cancellation_does_not_pollute_next_request(environment, endpoint, monkeypatch):
    client, _, _ = environment
    url, app = endpoint
    token = issue(client, login(client))
    original = app.state.refunds.order
    started = threading.Event()

    async def delayed(actor, number):
        started.set()
        await asyncio.sleep(.5)
        return await original(actor, number)
    monkeypatch.setattr(app.state.refunds, 'order', delayed)

    async def scenario():
        async with connect(url, token) as mcp:
            task = asyncio.create_task(mcp.call_read_tool('get_order', {'order_no': 'ORDER-1'}))
            assert await asyncio.to_thread(started.wait, 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            monkeypatch.setattr(app.state.refunds, 'order', original)
            result = await mcp.call_read_tool('get_order', {'order_no': 'ORDER-2'})
            assert result.structured_content['order_no'] == 'ORDER-2'
    asyncio.run(scenario())


def test_client_stops_on_auth_failure_without_retry(environment, endpoint):
    url, _ = endpoint
    async def scenario():
        async with connect(url, 'invalid'):
            pytest.fail('unauthenticated client initialized')
    with pytest.raises(ClientFailure, match='UNAUTHENTICATED'):
        asyncio.run(scenario())


def test_log_redaction_and_trace_matches_business_audit(environment, endpoint, caplog):
    import logging

    client, engine, _ = environment
    url, _ = endpoint
    headers = login(client)
    token = issue(client, headers)
    reason = 'private-business-reason'
    confirm = confirmation(client, headers, reason=reason)
    with caplog.at_level(logging.INFO, logger='refunddesk.mcp'):
        result = post(url, token, 'tools/call', {'name': 'create_refund_request',
            'arguments': {'order_no': 'ORDER-1', 'reason': reason},
            '_meta': {'refunddesk/operation': {'confirmation_id': confirm, 'idempotency_key': 'log-key'},
                      'refunddesk/run_id': 'safe-run-1'}})
    assert result.json()['result']['structuredContent']['state'] == 'pending'
    entries = [json.loads(r.message) for r in caplog.records if r.name == 'refunddesk.mcp']
    assert entries[-1]['agent_run_id'] == 'safe-run-1'
    assert entries[-1]['trace_id'] == scalar(engine, 'SELECT trace_id FROM audit_events')
    log = json.dumps(entries)
    assert token not in log and confirm not in log and reason not in log


def test_current_policy_history_and_invalid_resource_uri(environment, endpoint):
    client, engine, clock = environment
    url, _ = endpoint
    token = issue(client, login(client))
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO refund_policies
            SELECT tenant_id,'v2',:future,rules FROM refund_policies WHERE tenant_id='a'"""),
            {'future': clock.now() + timedelta(days=1)})
    async def scenario():
        async with connect(url, token) as mcp:
            assert json.loads((await mcp.read_policy()).contents[0].text)['version'] == 'v1'
            assert json.loads((await mcp.read_policy('v2')).contents[0].text)['version'] == 'v2'
            for uri in ['refund-policy://versions/v1/extra', 'refund-policy://current?tenant_id=b',
                        'https://evil.invalid/policy', 'refund-policy://versions/absent']:
                with pytest.raises(MCPError, match='NOT_FOUND'):
                    await mcp.session.read_resource(uri)
    asyncio.run(scenario())


def test_client_read_retry_is_bounded_and_does_not_retry_business_denial(environment, endpoint, monkeypatch):
    client, _, _ = environment
    url, app = endpoint
    token = issue(client, login(client))
    original = app.state.refunds.order
    calls = 0

    async def unavailable(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise OSError('temporary')
    monkeypatch.setattr(app.state.refunds, 'order', unavailable)
    async def scenario():
        async with connect(url, token) as mcp:
            result = await mcp.call_read_tool('get_order', {'order_no': 'ORDER-1'})
            assert result.structured_content['code'] == 'SERVICE_UNAVAILABLE'
            assert calls == 2
            monkeypatch.setattr(app.state.refunds, 'order', original)
            result = await mcp.call_read_tool('get_order', {'order_no': 'MISSING'})
            assert result.structured_content['code'] == 'NOT_FOUND'
    asyncio.run(scenario())


def test_workbench_confirm_reconnect_approve_audit(environment, endpoint, monkeypatch):
    client, engine, _ = environment
    monkeypatch.setenv('MODEL_PROVIDER', 'demo')
    monkeypatch.setenv('MCP_BASE_URL', endpoint[0])
    headers = login(client)
    base = '/api/agent/runs'
    response = client.post(base, headers=headers, json={'message': '查看订单 ORDER-1 是否能退款，原因是重复购买。'})
    assert response.status_code == 202
    path = base + '/' + response.json()['id']
    events = client.get(path).json()
    assert events['state'] == 'confirmation'
    proposal = events['events'][-1]
    assert proposal['data']['amount_minor'] == 12000
    assert client.get(path, params={'after': proposal['seq']-1}).json()['events'] == [proposal]
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 0
    assert client.post(path+'/confirm', headers=headers, json={'approved': True}).status_code == 422
    assert client.post(path+'/confirm').status_code == 403
    result = client.post(path+'/confirm', headers=headers).json()
    assert result['state'] == 'pending', result
    assert client.post(path+'/confirm', headers=headers).json() == result
    assert all(s['kind'] != 'credential' for s in client.get(path).json()['events'])
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 1
    login(client, 'b-support', 'b')
    assert client.get(path).status_code == 404
    supervisor = login(client, 'a-supervisor')
    assert client.get(path).status_code == 403
    rid = result['request_id']
    assert client.get('/api/approvals').json()['items'][0]['id'] == rid
    decision = {'decision': 'approve', 'note': '同意'}
    assert client.post('/api/approvals/'+rid+'/decision', headers=supervisor, json=decision).json()['state'] == 'approved'
    assert client.post('/api/approvals/'+rid+'/decision', headers=supervisor, json=decision).status_code == 409
    login(client, 'a-auditor')
    assert client.get('/api/refunds/'+rid).json()['request']['state'] == 'approved'
    assert client.get('/api/audit-events', params={'request_id':rid}).json()['items']


def test_workbench_clarify_and_cancel(environment, endpoint, monkeypatch):
    client, _, _ = environment
    monkeypatch.setenv('MCP_BASE_URL', endpoint[0])
    monkeypatch.setenv('MODEL_PROVIDER', 'demo')
    headers = login(client)
    base = '/api/agent/runs'

    def start(message, **extra):
        response = client.post(base, headers=headers, json={'message':message, **extra})
        assert response.status_code == 202, response.text
        return response.json()['id']

    first = start('申请订单 ORDER-2 退款')
    assert client.get(base+'/'+first).json()['state'] == 'clarification'
    second = start('重复购买', parent_run_id=first)
    result = client.post(base+'/'+second+'/confirm', headers=headers).json()
    assert result['state'] == 'pending', result
    third = start('取消申请 '+result['request_id']+'，原因是客户要求。')
    proposal = client.get(base+'/'+third).json()['events'][-1]
    assert proposal['data']['target'] == result['request_id']
    closed = client.post(base+'/'+third+'/confirm', headers=headers).json()
    assert closed['state'] == 'closed' and closed['close_reason'] == 'CANCELLED'


def test_workbench_recovers_lost_confirmation_response(environment, endpoint, monkeypatch):
    from refunddesk.entrypoints.api import app

    client, engine, _ = environment
    monkeypatch.setenv('MCP_BASE_URL', endpoint[0])
    monkeypatch.setenv('MODEL_PROVIDER', 'demo')
    headers = login(client)
    path = '/api/agent/runs/' + client.post('/api/agent/runs', headers=headers,
        json={'message':'申请订单 ORDER-1 退款，原因是重复购买。'}).json()['id']
    submit = app.state.runs.submit
    operations = []

    async def lose_first_response(token, card, credential, key):
        result = await submit(token, card, credential, key)
        operations.append((credential, key))
        return {'code':'TOOL_OUTCOME_UNKNOWN'} if len(operations) == 1 else result

    monkeypatch.setattr(app.state.runs, 'submit', lose_first_response)
    assert client.post(path+'/confirm', headers=headers).json()['code'] == 'TOOL_OUTCOME_UNKNOWN'
    assert client.get(path).json()['state'] == 'unknown'
    assert client.post(path+'/confirm', headers=headers).json()['state'] == 'pending'
    assert len(operations) == 2 and operations[0] == operations[1]
    assert scalar(engine, 'SELECT count(*) FROM refund_requests') == 1


def test_discard_is_persistent_and_prevents_confirmation(environment, endpoint, monkeypatch):
    client, engine, _ = environment
    monkeypatch.setenv('MCP_BASE_URL', endpoint[0])
    monkeypatch.setenv('MODEL_PROVIDER','demo')
    headers = login(client)
    run = client.post('/api/agent/runs',headers=headers,json={'message':'申请订单 ORDER-1 退款，原因是重复购买。'}).json()
    path = '/api/agent/runs/'+run['id']
    assert client.post(path+'/discard',headers=headers).status_code == 204
    assert client.get(path).json()['state'] == 'discarded'
    assert client.post(path+'/confirm',headers=headers).status_code == 422
    assert scalar(engine,'SELECT count(*) FROM refund_requests') == 0
