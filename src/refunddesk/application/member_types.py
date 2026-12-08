from datetime import datetime
from typing import Literal, Protocol, TypedDict


class Member(TypedDict):
    user_id: str
    display_name: str
    management: str
    roles: list[str]
    state: str
    enabled: bool


class Registration(TypedDict):
    tenant_id: str
    owner_id: str
    display_name: str
    name: str
    roles: list[str]


class MemberPort(Protocol):
    async def lock_tenant(self, tenant: str, *, shared: bool = False) -> None: ...
    async def tenant_owner(self, tenant: str) -> str | None: ...
    async def tenant_name(self, tenant: str) -> str: ...
    async def register_key(self, key: str) -> Registration | None: ...
    async def save_registration(self, key: str, tenant: str, user: str, now: datetime) -> None: ...
    async def allocate(self, kind: Literal["tenant", "user"], base: str, name: str) -> str: ...
    async def password(self, user: str, encoded: str) -> None: ...
    async def members(self, tenant: str, limit: int, offset: int) -> list[Member]: ...
    async def member(self, tenant: str, user: str) -> Member | None: ...
    async def save_member(
        self,
        tenant: str,
        user: str,
        management: str,
        roles: list[str],
        state: str,
        invite: str | None,
        expires: datetime | None,
    ) -> None: ...
    async def invitation(self, hashed: str, now: datetime) -> dict[str, str] | None: ...
    async def blockers(self, tenant: str, target: str, now: datetime) -> list[str]: ...
    async def revoke_member(self, tenant: str, user: str) -> None: ...
    async def member_event(
        self,
        tenant: str,
        actor: str,
        target: str,
        action: str,
        details: dict[str, object],
        now: datetime,
    ) -> None: ...
