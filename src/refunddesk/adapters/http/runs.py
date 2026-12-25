from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Query, Request, Response
from pydantic import StringConstraints

from refunddesk.adapters.http.api import Current, Input, Name
from refunddesk.application.runs import RunService

router = APIRouter(prefix='/api/agent/runs')


class Message(Input):
    parent_run_id: Name | None = None
    message: Annotated[str, StringConstraints(min_length=1, max_length=2000, strip_whitespace=True)]


def service(request: Request) -> RunService:
    runs: RunService = request.app.state.runs
    return runs


async def token(request: Request) -> str:
    issued = await request.app.state.mcp_access.issue(request.cookies['rd_session'],
                                                     request.headers.get('X-CSRF-Token'))
    return str(issued['access_token'])


@router.post('', status_code=202)
async def start(data: Message, actor: Current, request: Request, tasks: BackgroundTasks) -> dict[str, str]:
    actor.require('support')
    access = await token(request)
    runs = service(request)
    run, prompt = await runs.start(actor, data.message, request.state.trace, data.parent_run_id)
    tasks.add_task(runs.execute, actor, run, access, prompt)
    return {'id': run}


@router.get('/{run}')
async def view(run: Name, actor: Current, request: Request,
               after: Annotated[int, Query(ge=0)] = 0) -> dict[str, object]:
    return await service(request).view(actor, run, after)


@router.post('/{run}/confirm')
async def confirm(run: Name, actor: Current, request: Request) -> dict[str, object]:
    from refunddesk.application.services import BusinessError
    if await request.body() not in {b'', b'{}'} or request.query_params:
        raise BusinessError('INVALID_INPUT')
    return await service(request).confirm(actor, run, await token(request))


@router.post('/{run}/discard', status_code=204)
async def discard(run: Name, actor: Current, request: Request) -> Response:
    await service(request).discard(actor, run)
    return Response(status_code=204)
