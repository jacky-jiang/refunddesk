from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from pydantic import Field

from refunddesk.adapters.http.api import Current, Input, Limit, Name, Offset, public_write
from refunddesk.application.members import TenantService

router = APIRouter(prefix="/api")
Role = Literal["support", "supervisor", "auditor"]
Password = Annotated[str, Field(min_length=12, max_length=128)]


class Names(Input):
    tenant_name: Name
    name: Name


class Register(Names):
    password: Password
    roles: list[Role] = Field(default_factory=list, max_length=3)


class Roles(Input):
    admin: bool = False
    roles: list[Role] = Field(max_length=3)


class Invite(Roles):
    name: Name


class Activate(Input):
    token: Name
    password: Password


def service(request: Request) -> TenantService:
    tenants: TenantService = request.app.state.tenants
    return tenants


@router.post("/tenants/preview", dependencies=[Depends(public_write)])
async def preview(data: Names, request: Request) -> dict[str, str]:
    tenant = str(request.app.state.id_stem("tenant", "", data.tenant_name))
    return {
        "tenant_id": tenant,
        "user_id": str(request.app.state.id_stem("user", tenant, data.name)),
    }


@router.post("/tenants", status_code=201, dependencies=[Depends(public_write)])
async def register(
    data: Register, request: Request, idempotency_key: Annotated[UUID, Header()]
) -> dict[str, str]:
    return await service(request).register(
        data.tenant_name, data.name, data.password, str(idempotency_key), list(data.roles)
    )


@router.post("/auth/activate", dependencies=[Depends(public_write)])
async def activate(data: Activate, request: Request) -> dict[str, str]:
    return await service(request).activate(data.token, data.password)


@router.get("/tenant/members")
async def members(
    request: Request, actor: Current, limit: Limit = 50, offset: Offset = 0
) -> dict[str, object]:
    return await service(request).list_members(actor, limit, offset)


@router.post("/tenant/members", status_code=201)
async def add(data: Invite, request: Request, actor: Current) -> dict[str, str]:
    return await service(request).invite(actor, data.name, data.admin, list(data.roles))


@router.post("/tenant/members/{user}/roles")
async def roles(user: Name, data: Roles, request: Request, actor: Current) -> dict[str, str]:
    return await service(request).change(actor, user, "roles", data.admin, list(data.roles))


@router.post("/tenant/members/{user}/remove")
async def remove(user: Name, request: Request, actor: Current) -> dict[str, str]:
    return await service(request).change(actor, user, "remove")


@router.post("/tenant/members/{user}/reinvite")
async def reinvite(user: Name, request: Request, actor: Current) -> dict[str, str]:
    return await service(request).change(actor, user, "reinvite")
