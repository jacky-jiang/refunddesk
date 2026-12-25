import asyncio
import secrets
from datetime import timedelta
from typing import Literal

from refunddesk.application.member_types import Member
from refunddesk.application.ports import Clock, Passwords, Repository, UowFactory
from refunddesk.application.services import Actor, BusinessError, digest, required

BUSINESS_ROLES = {"support", "supervisor", "auditor"}


class RemovalBlocked(BusinessError):
    def __init__(self, requests: list[str]) -> None:
        super().__init__("MEMBER_REQUIRED")
        self.requests = requests


class TenantService:
    def __init__(self, factory: UowFactory, clock: Clock, passwords: Passwords) -> None:
        self.factory, self.clock, self.passwords = factory, clock, passwords

    async def provision_owner(self, tenant: str, user: str) -> None:
        """Privileged CLI use case for existing tenants; never expose through an HTTP route."""
        async with self.factory() as uow:
            repo = uow.repo
            await repo.lock_tenant(tenant)
            existing = await repo.tenant_owner(tenant)
            if existing == user:
                return
            if existing:
                raise BusinessError("OWNER_ALREADY_EXISTS")
            member = await repo.member(tenant, user)
            if (
                not member
                or not member["enabled"]
                or member["state"] != "active"
                or not await repo.credentials(user)
            ):
                raise BusinessError("ACTIVE_MEMBER_REQUIRED")
            await repo.save_member(tenant, user, "owner", member["roles"], "active", None, None)
            await repo.member_event(
                tenant,
                user,
                user,
                "owner_provisioned",
                {"source": "privileged_cli"},
                self.clock.now(),
            )
            await uow.commit()

    async def register(
        self, name: str, person: str, password: str, key: str, roles: list[str]
    ) -> dict[str, str]:
        roles = self.check_roles("owner", roles)
        encoded = await asyncio.to_thread(self.passwords.encode, password)
        async with self.factory() as uow:
            repo = uow.repo
            await repo.lock_key("register:" + key)
            previous = await repo.register_key(key)
            if previous:
                stored = await repo.credentials(previous["owner_id"])
                if (
                    previous["name"] != name
                    or previous["display_name"] != person
                    or previous["roles"] != roles
                    or not await asyncio.to_thread(self.passwords.verify, password, stored)
                ):
                    raise BusinessError("IDEMPOTENCY_CONFLICT")
                return {"tenant_id": previous["tenant_id"], "user_id": previous["owner_id"]}
            tenant = await repo.allocate("tenant", "", name)
            owner = await repo.allocate("user", tenant, person)
            await repo.password(owner, encoded)
            await repo.save_member(tenant, owner, "owner", roles, "active", None, None)
            now = self.clock.now()
            await repo.save_registration(key, tenant, owner, now)
            await repo.member_event(tenant, owner, owner, "registered", {"roles": roles}, now)
            await uow.commit()
        return {"tenant_id": tenant, "user_id": owner}

    def check_roles(self, management: str, roles: list[str]) -> list[str]:
        if set(roles) - BUSINESS_ROLES or (not roles and management == "member"):
            raise BusinessError("INVALID_INPUT")
        return sorted(set(roles))

    async def authorize(self, repo: Repository, actor: Actor, *, shared: bool = False) -> None:
        await repo.lock_tenant(actor.tenant_id, shared=shared)
        current = await repo.member(actor.tenant_id, actor.user_id)
        if (
            not current
            or current["state"] != "active"
            or not current["enabled"]
            or current["management"] not in {"owner", "admin"}
        ):
            raise BusinessError("FORBIDDEN")

    async def list_members(self, actor: Actor, limit: int, offset: int) -> dict[str, object]:
        async with self.factory() as uow:
            await self.authorize(uow.repo, actor, shared=True)
            return {
                "name": await uow.repo.tenant_name(actor.tenant_id),
                "items": await uow.repo.members(actor.tenant_id, limit, offset),
            }

    async def invite(
        self, actor: Actor, name: str, admin: bool, roles: list[str]
    ) -> dict[str, str]:
        management = "admin" if admin else "member"
        roles = self.check_roles(management, roles)
        async with self.factory() as uow:
            await self.authorize(uow.repo, actor)
            user = await uow.repo.allocate("user", actor.tenant_id, name)
            token = await self.save_invite(uow.repo, actor.tenant_id, user, management, roles)
            await uow.repo.member_event(
                actor.tenant_id,
                actor.user_id,
                user,
                "invited",
                {"management": management, "roles": roles},
                self.clock.now(),
            )
            await uow.commit()
        return {"user_id": user, "activation_token": token}

    async def save_invite(
        self, repo: Repository, tenant: str, user: str, management: str, roles: list[str]
    ) -> str:
        token = secrets.token_urlsafe(32)
        await repo.save_member(
            tenant,
            user,
            management,
            roles,
            "invited",
            digest(token),
            self.clock.now() + timedelta(hours=24),
        )
        return token

    async def activate(self, token: str, password: str) -> dict[str, str]:
        hashed = digest(token)
        async with self.factory() as uow:
            candidate = await uow.repo.invitation(hashed, self.clock.now())
            if not candidate:
                raise BusinessError("ACTIVATION_INVALID")
            await uow.repo.lock_tenant(candidate["tenant_id"])
            if not await uow.repo.invitation(hashed, self.clock.now()):
                raise BusinessError("ACTIVATION_INVALID")
            tenant, user = candidate["tenant_id"], candidate["user_id"]
            member = required(await uow.repo.member(tenant, user))
            if not member["enabled"]:
                raise BusinessError("ACTIVATION_INVALID")
            encoded = await asyncio.to_thread(self.passwords.encode, password)
            await uow.repo.password(user, encoded)
            await uow.repo.save_member(
                tenant, user, member["management"], member["roles"], "active", None, None
            )
            await uow.repo.member_event(tenant, user, user, "activated", {}, self.clock.now())
            await uow.commit()
            return {"tenant_id": tenant, "user_id": user}

    async def change(
        self,
        actor: Actor,
        user: str,
        action: Literal["roles", "remove", "reinvite"],
        admin: bool = False,
        roles: list[str] | None = None,
    ) -> dict[str, str]:
        tenant = actor.tenant_id
        async with self.factory() as uow:
            repo = uow.repo
            await self.authorize(repo, actor)
            member: Member = required(await repo.member(tenant, user))
            if member["state"] == "removed":
                raise BusinessError("NOT_FOUND")
            owner = member["management"] == "owner"
            if user == actor.user_id or (owner and (action != "roles" or admin)):
                raise BusinessError("MEMBER_PROTECTED")
            management = "owner" if owner else ("admin" if admin else "member")
            grants = (
                self.check_roles(management, roles or []) if action == "roles" else member["roles"]
            )
            if (
                member["state"] == "active"
                and member["enabled"]
                and "supervisor" in member["roles"]
                and (action == "remove" or "supervisor" not in grants)
            ):
                blocked = await repo.blockers(tenant, user, self.clock.now())
                if blocked:
                    raise RemovalBlocked(blocked)
            output = {"user_id": user}
            if action == "reinvite":
                if member["state"] != "invited":
                    raise BusinessError("INVALID_ACTION")
                output["activation_token"] = await self.save_invite(
                    repo, tenant, user, member["management"], grants
                )
            elif action == "remove":
                await repo.save_member(tenant, user, "member", [], "removed", None, None)
                await repo.revoke_member(tenant, user)
            elif member["state"] == "invited":
                output["activation_token"] = await self.save_invite(
                    repo, tenant, user, management, grants
                )
            else:
                await repo.save_member(tenant, user, management, grants, "active", None, None)
            await repo.member_event(
                tenant,
                actor.user_id,
                user,
                action,
                {
                    "old_roles": member["roles"],
                    "old_management": member["management"],
                    "roles": grants if action != "remove" else [],
                    "management": management if action == "roles" else member["management"],
                },
                self.clock.now(),
            )
            await uow.commit()
            return output
