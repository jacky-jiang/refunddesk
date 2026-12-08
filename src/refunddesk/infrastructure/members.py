import json
import re
from datetime import datetime
from typing import Literal

from pydantic import TypeAdapter
from pypinyin import Style, lazy_pinyin

from refunddesk.application.member_types import Member, Registration
from refunddesk.infrastructure.queries import SqlQueries

MEMBER = TypeAdapter(Member)


def short_name(name: str, initials: bool) -> str:
    spelling = "".join(lazy_pinyin(name, style=Style.FIRST_LETTER if initials else Style.NORMAL))
    return re.sub(r"[^a-z0-9]+", "-", spelling.lower()).strip("-")


def id_stem(kind: Literal["tenant", "user"], base: str, name: str) -> str:
    if kind == "tenant":
        return short_name(name, False)[:10].strip("-") or "tenant"
    return (base[:10].rstrip("-") + "-" + (short_name(name, True) or "user"))[:16].rstrip("-")


class SqlMembers(SqlQueries):
    async def lock_tenant(self, tenant: str, *, shared: bool = False) -> None:
        await self.one(
            "SELECT id FROM tenants WHERE id=:t " + ("FOR SHARE" if shared else "FOR UPDATE"),
            {"t": tenant},
        )

    async def tenant_owner(self, tenant: str) -> str | None:
        row = await self.one(
            "SELECT user_id FROM member_profiles WHERE tenant_id=:t AND management='owner'",
            {"t": tenant},
        )
        return str(row["user_id"]) if row else None

    async def tenant_name(self, tenant: str) -> str:
        row = await self.one("SELECT name FROM tenants WHERE id=:t", {"t": tenant})
        return str(row["name"]) if row else ""

    async def register_key(self, key: str) -> Registration | None:
        row = await self.one(
            """SELECT r.tenant_id,r.owner_id,u.display_name,t.name,
            e.details->'roles' AS roles
            FROM tenant_registrations r JOIN users u ON u.id=r.owner_id JOIN tenants t ON t.id=r.tenant_id
            JOIN member_events e ON e.tenant_id=t.id AND e.target=r.owner_id AND e.action='registered'
            WHERE request_key=CAST(:key AS uuid)""",
            {"key": key},
        )
        return TypeAdapter(Registration).validate_python(row) if row else None

    async def save_registration(self, key: str, tenant: str, user: str, now: datetime) -> None:
        await self.execute(
            "INSERT INTO tenant_registrations VALUES (CAST(:key AS uuid),:t,:u)",
            {"key": key, "t": tenant, "u": user},
        )
        await self.execute(
            """INSERT INTO refund_policies VALUES (:t,'v1',:now,CAST(:rules AS jsonb))""",
            {
                "t": tenant,
                "now": now,
                "rules": json.dumps(
                    {
                        "apply_hours": 168,
                        "approval_hours": 24,
                        "execution_start_minutes": 30,
                        "full_refund_only": True,
                        "unshipped_only": True,
                        "supervisor_required": True,
                    }
                ),
            },
        )

    async def allocate(self, kind: Literal["tenant", "user"], base: str, name: str) -> str:
        if kind == "tenant":
            sql = "INSERT INTO tenants(id,name) VALUES (:id,:name) ON CONFLICT DO NOTHING RETURNING id"
        else:
            sql = "INSERT INTO users(id,display_name) VALUES (:id,:name) ON CONFLICT DO NOTHING RETURNING id"
        stem = id_stem(kind, base, name)
        index = 1
        while True:
            suffix = "" if index == 1 else "-" + str(index)
            max_len = 10 if kind == "tenant" else 16
            candidate = stem[: max_len - len(suffix)].rstrip("-") + suffix
            if await self.one(sql, {"id": candidate, "name": name}):
                return candidate
            index += 1

    async def password(self, user: str, encoded: str) -> None:
        await self.execute("INSERT INTO user_credentials VALUES (:u,:h)", {"u": user, "h": encoded})

    async def members(self, tenant: str, limit: int, offset: int) -> list[Member]:
        rows = await self.many(
            """SELECT * FROM tenant_members WHERE tenant_id=:t AND state<>'removed'
            ORDER BY (management='owner') DESC,user_id LIMIT :lim OFFSET :off""",
            {"t": tenant, "lim": limit, "off": offset},
        )
        return [MEMBER.validate_python(r) for r in rows]

    async def member(self, tenant: str, user: str) -> Member | None:
        row = await self.one(
            "SELECT * FROM tenant_members WHERE tenant_id=:t AND user_id=:u",
            {"t": tenant, "u": user},
        )
        return MEMBER.validate_python(row) if row else None

    async def save_member(
        self,
        tenant: str,
        user: str,
        management: str,
        roles: list[str],
        state: str,
        invite: str | None,
        expires: datetime | None,
    ) -> None:
        params = {
            "t": tenant,
            "u": user,
            "m": management,
            "r": roles,
            "s": state,
            "h": invite,
            "e": expires,
        }
        await self.execute(
            """INSERT INTO member_profiles VALUES (:t,:u,:m,CAST(:r AS text[]),:s,:h,:e)
            ON CONFLICT (tenant_id,user_id) DO UPDATE SET management=excluded.management,
            roles=excluded.roles,state=excluded.state,invite_hash=excluded.invite_hash,
            expires_at=excluded.expires_at""",
            params,
        )
        await self.execute(
            """INSERT INTO memberships SELECT :t,:u,unnest(CAST(:r AS text[]))
            ON CONFLICT DO NOTHING""",
            params,
        )

    async def invitation(self, hashed: str, now: datetime) -> dict[str, str] | None:
        row = await self.one(
            """SELECT tenant_id,user_id FROM member_profiles
            WHERE invite_hash=:h AND state='invited' AND expires_at>:now""",
            {"h": hashed, "now": now},
        )
        return {k: str(v) for k, v in row.items()} if row else None

    async def blockers(self, tenant: str, target: str, now: datetime) -> list[str]:
        rows = await self.many(
            """SELECT r.id FROM refund_requests r WHERE r.tenant_id=:t AND
            ((r.state='pending' AND r.approve_by>:now AND r.applicant_id<>:u) OR
             r.state IN ('approved','executing','reconciling','manual'))
            AND NOT EXISTS(SELECT 1 FROM tenant_members m WHERE m.tenant_id=r.tenant_id
                AND m.user_id<>:u AND m.enabled AND m.state='active' AND 'supervisor'=ANY(m.roles)
                AND EXISTS(SELECT 1 FROM user_credentials c WHERE c.user_id=m.user_id)
                AND (r.state<>'pending' OR m.user_id<>r.applicant_id))
            ORDER BY r.id""",
            {"t": tenant, "u": target, "now": now},
        )
        return [str(r["id"]) for r in rows]

    async def revoke_member(self, tenant: str, user: str) -> None:
        await self.execute(
            "DELETE FROM auth_sessions WHERE tenant_id=:t AND user_id=:u", {"t": tenant, "u": user}
        )

    async def member_event(
        self,
        tenant: str,
        actor: str,
        target: str,
        action: str,
        details: dict[str, object],
        now: datetime,
    ) -> None:
        await self.execute(
            """INSERT INTO member_events(tenant_id,actor,target,action,details,occurred_at)
            VALUES (:t,:a,:u,:k,CAST(:d AS jsonb),:now)""",
            {
                "t": tenant,
                "a": actor,
                "u": target,
                "k": action,
                "d": json.dumps(details),
                "now": now,
            },
        )
