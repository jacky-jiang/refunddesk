from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from refunddesk.application.ports import Clock, UowFactory
from refunddesk.application.services import Actor, BusinessError, RefundService, required

Emit = Callable[[str, dict[str, Any], str], Awaitable[None]]
Runner = Callable[[str, str, Emit, str], Awaitable[None]]
Submit = Callable[[str, dict[str, Any], str, str], Awaitable[dict[str, Any]]]


class RunService:
    def __init__(self, factory: UowFactory, clock: Clock, refunds: RefundService,
                 runner: Runner, submit: Submit) -> None:
        self.factory, self.clock, self.refunds = factory, clock, refunds
        self.runner, self.submit = runner, submit

    async def start(self, actor: Actor, message: str, trace: str,
                    parent: str | None = None) -> tuple[str, str]:
        actor.require('support')
        run = str(uuid4())
        async with self.factory() as uow:
            prompt = message
            if parent:
                previous = required(await uow.repo.run_info(actor.tenant_id, actor.user_id, parent, False))
                if previous['state'] != 'clarification':
                    raise BusinessError('INVALID_ACTION')
                events = await uow.repo.steps(actor.tenant_id, parent, 0)
                first, last = events[0]['data'], events[-1]['data']
                if not isinstance(first, dict) or not isinstance(last, dict):
                    raise BusinessError('INVALID_INPUT')
                prefix = '原因是' if last.get('missing') == 'reason' else ''
                prompt = str(first['text']) + '\n' + prefix + message
                if len(prompt) > 4000:
                    raise BusinessError('INVALID_INPUT')
            await uow.repo.new_run(actor.tenant_id, actor.user_id, run, trace, self.clock.now())
            await uow.repo.step(actor.tenant_id, run, 'message', {'text': prompt}, 'running')
            await uow.commit()
        return run, prompt

    async def execute(self, actor: Actor, run: str, token: str, message: str) -> None:
        async def emit(kind: str, data: dict[str, Any], state: str) -> None:
            async with self.factory() as uow:
                info = required(await uow.repo.run_info(actor.tenant_id, actor.user_id, run, True))
                if info['state'] == 'running':
                    await uow.repo.step(actor.tenant_id, run, kind, data, state)
                    await uow.commit()
        await self.runner(token, message, emit, run)

    async def view(self, actor: Actor, run: str, after: int) -> dict[str, object]:
        actor.require('support')
        async with self.factory() as uow:
            info = required(await uow.repo.run_info(actor.tenant_id, actor.user_id, run, True))
            started = info['started_at']
            if (info['state'] == 'running' and isinstance(started, datetime)
                    and self.clock.now() - started > timedelta(seconds=65)):
                info['state'] = 'failed'
                await uow.repo.step(actor.tenant_id, run, 'error', {'code': 'RUN_INTERRUPTED'}, 'failed')
            steps = await uow.repo.steps(actor.tenant_id, run, after)
            await uow.commit()
            return {**info, 'events': [s for s in steps if s['kind'] != 'credential']}

    async def discard(self, actor: Actor, run: str) -> None:
        actor.require('support')
        async with self.factory() as uow:
            info = required(await uow.repo.run_info(actor.tenant_id, actor.user_id, run, True))
            if info['state'] == 'discarded':
                return
            if info['state'] != 'confirmation':
                raise BusinessError('INVALID_ACTION')
            await uow.repo.step(actor.tenant_id, run, 'discarded', {}, 'discarded')
            await uow.commit()

    async def confirm(self, actor: Actor, run: str, token: str) -> dict[str, Any]:
        actor.require('support')
        tenant = actor.tenant_id
        async with self.factory() as uow:
            info = required(await uow.repo.run_info(tenant, actor.user_id, run, False))
            steps = await uow.repo.steps(tenant, run, 0)
            records = {s['kind']: s['data'] for s in steps}
            if 'submitted' in records and isinstance(records['submitted'], dict):
                return records['submitted']
            card = records.get('proposal')
            if info['state'] not in {'confirmation', 'submitting', 'unknown'} or not isinstance(card, dict):
                raise BusinessError('INVALID_ACTION')
        credential = records.get('credential')
        if not isinstance(credential, dict):
            confirmation = await self.refunds.confirm(actor, card['action'], card['target'], card['reason'])
            if confirmation['confirmed_action'] != card:
                raise BusinessError('CONFIRMATION_INVALID')
            async with self.factory() as uow:
                info = required(await uow.repo.run_info(tenant, actor.user_id, run, True))
                if info['state'] != 'confirmation':
                    raise BusinessError('SUBMISSION_IN_PROGRESS')
                credential = {'id': confirmation['confirmation_id']}
                await uow.repo.step(tenant, run, "credential", dict(credential), 'submitting')
                await uow.commit()
        result = await self.submit(token, dict(card), credential['id'], run)
        async with self.factory() as uow:
            info = required(await uow.repo.run_info(tenant, actor.user_id, run, True))
            if info['state'] == 'done':
                steps = await uow.repo.steps(tenant, run, 0)
                saved = next(s['data'] for s in steps if s['kind'] == 'submitted')
                if isinstance(saved, dict):
                    return saved
                raise BusinessError('UNEXPECTED_RESULT')
            if 'code' in result:
                state = 'unknown' if result['code'] == 'TOOL_OUTCOME_UNKNOWN' else 'failed'
                if state == info['state']:
                    return result
                kind = 'error'
            else:
                kind, state = 'submitted', 'done'
            await uow.repo.step(tenant, run, kind, result, state)
            await uow.commit()
        return result
