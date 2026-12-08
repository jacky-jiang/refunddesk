import asyncio
from datetime import timedelta
from uuid import uuid4

from conftest import PASSWORD, create, login
from sqlalchemy import text

from refunddesk.application.members import RemovalBlocked, TenantService
from refunddesk.application.services import Actor
from refunddesk.db import open_engine
from refunddesk.infrastructure.identity import ScryptPasswords
from refunddesk.infrastructure.storage import SqlUnitOfWork

PUBLIC = {"X-CSRF-Protection": "1"}


def signup(client, tenant="星河科技", person="张敏", key=None):
    return client.post(
        "/api/tenants",
        headers={**PUBLIC, "Idempotency-Key": key or str(uuid4())},
        json={"tenant_name": tenant, "name": person, "password": PASSWORD},
    )


def invite(client, headers, name, roles, admin=False):
    response = client.post(
        "/api/tenant/members", headers=headers, json={"name": name, "roles": roles, "admin": admin}
    )
    assert response.status_code == 201, response.text
    return response.json()


def activate(client, token):
    return client.post(
        "/api/auth/activate", headers=PUBLIC, json={"token": token, "password": PASSWORD}
    )


def test_signup_idempotency_global_ids_and_access(environment):
    client, _, _ = environment
    key = str(uuid4())
    first = signup(client, key=key).json()
    assert set(first) == {"user_id", "tenant_id"}
    assert first["user_id"].startswith(first["tenant_id"] + "-")
    assert signup(client, key=key).json() == first
    assert signup(client, person="另一个人", key=key).status_code == 409
    other = signup(client).json()
    assert other["tenant_id"] != first["tenant_id"] and other["user_id"] != first["user_id"]
    headers = login(client, first["user_id"], first["tenant_id"])
    assert client.get("/api/auth/me").json()["roles"] == ["owner"]
    assert client.get("/api/audit-events").status_code == 403
    assert client.post("/api/auth/mcp-token", headers=headers).status_code == 403
    item = invite(client, headers, "张敏", ["support", "auditor"])
    assert item["user_id"] != first["user_id"] and len(item["user_id"]) <= 16
    assert (
        client.post("/api/tenant/members", json={"name": "A", "roles": ["support"]}).status_code
        == 403
    )
    assert activate(client, item["activation_token"]).status_code == 200
    assert activate(client, item["activation_token"]).status_code == 409
    assert (
        client.post(
            "/api/tenant/members/" + first["user_id"] + "/remove", headers=headers
        ).status_code
        == 409
    )
    own = login(client, item["user_id"], first["tenant_id"])
    assert set(client.get("/api/auth/me").json()["roles"]) == {"support", "auditor"}
    assert client.get("/api/tenant/members").status_code == 403
    assert client.post("/api/auth/mcp-token", headers=own).status_code == 200
    second_headers = login(client, other["user_id"], other["tenant_id"])
    assert (
        client.post(
            "/api/tenant/members/" + item["user_id"] + "/remove", headers=second_headers
        ).status_code
        == 404
    )


def test_expired_reissued_and_removed_invites(environment):
    client, _, clock = environment
    ids = signup(client).json()
    headers = login(client, ids["user_id"], ids["tenant_id"])
    item = invite(client, headers, "新同事", [], admin=True)
    path = "/api/tenant/members/" + item["user_id"]
    clock.value += timedelta(days=1)
    assert activate(client, item["activation_token"]).status_code == 409
    headers = login(client, ids["user_id"], ids["tenant_id"])
    token = client.post(path + "/reinvite", headers=headers).json()["activation_token"]
    assert client.post(path + "/remove", headers=headers).status_code == 200
    assert activate(client, token).status_code == 409


def legacy_owner(environment):
    from refunddesk.entrypoints.tenant_owner import assign

    client, _, _ = environment
    asyncio.run(assign("a", "a-auditor"))
    return login(client, "a-auditor")


def test_self_approval_exclusion_removal_and_history(environment):
    client, engine, _ = environment
    legacy_owner(environment)
    support = login(client, "a-dual")
    rid = create(client, support).json()["id"]
    owner = login(client, "a-auditor")
    path = "/api/tenant/members/a-supervisor"
    pending = invite(client, owner, "待激活主管", ["supervisor"])
    for op, body in [("roles", {"roles": ["support"]}), ("remove", {})]:
        response = client.post(path + "/" + op, headers=owner, json=body)
        assert response.status_code == 409 and response.json()["error"]["blocking_requests"] == [
            rid
        ]
    assert activate(client, pending["activation_token"]).status_code == 200
    assert client.post(path + "/remove", headers=owner).status_code == 200
    headers = login(client, pending["user_id"])
    assert (
        client.post(
            "/api/approvals/" + rid + "/decision",
            headers=headers,
            json={"decision": "approve", "note": "同意"},
        ).status_code
        == 200
    )
    owner = login(client, "a-auditor")
    assert client.post("/api/tenant/members/a-dual/remove", headers=owner).status_code == 200
    for state in ["approved", "executing", "reconciling", "manual"]:
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE refund_requests SET state=:s WHERE id=:id"), {"s": state, "id": rid}
            )
        blocked = client.post(
            "/api/tenant/members/" + pending["user_id"] + "/remove", headers=owner
        )
        assert blocked.json()["error"]["blocking_requests"] == [rid]
    with engine.begin() as conn:
        conn.execute(text("UPDATE refund_requests SET state='succeeded' WHERE id=:id"), {"id": rid})
    assert (
        client.post(
            "/api/tenant/members/" + pending["user_id"] + "/remove", headers=owner
        ).status_code
        == 200
    )
    detail = client.get("/api/refunds/" + rid).json()
    assert detail["request"]["applicant_id"] == "a-dual"
    assert any(e["actor"] == pending["user_id"] for e in detail["timeline"])


def test_concurrent_demotions_retain_one_supervisor(environment):
    client, _, clock = environment
    legacy_owner(environment)
    create(client, login(client))

    async def race():
        engine = open_engine()
        service = TenantService(lambda: SqlUnitOfWork(engine), clock, ScryptPasswords())
        owner = Actor("a", "a-auditor", frozenset({"owner", "auditor"}))
        try:
            return await asyncio.gather(
                *(
                    service.change(owner, u, "roles", False, ["support"])
                    for u in ["a-supervisor", "a-dual"]
                ),
                return_exceptions=True,
            )
        finally:
            await engine.dispose()

    results = asyncio.run(race())
    assert sum(isinstance(x, dict) for x in results) == 1
    assert sum(isinstance(x, RemovalBlocked) for x in results) == 1


def test_role_changes_apply_to_live_http_and_mcp_then_removal_revokes(environment):
    import pytest

    from refunddesk.application.mcp_access import McpAccessService
    from refunddesk.application.services import BusinessError

    client, engine, clock = environment
    legacy_owner(environment)
    user_headers = login(client)
    session = client.cookies.get("rd_session")
    token = client.post("/api/auth/mcp-token", headers=user_headers).json()["access_token"]
    # Hold the old session independently; logging in with the same browser would revoke it.
    client.cookies.clear()
    owner_headers = login(client, "a-auditor")
    owner_cookie = client.cookies.get("rd_session")
    assert (
        client.post(
            "/api/tenant/members/a-support/roles",
            headers=owner_headers,
            json={"roles": ["auditor"]},
        ).status_code
        == 200
    )
    client.cookies.clear()
    client.cookies.set("rd_session", session)
    assert client.get("/api/auth/me").json()["roles"] == ["auditor"]

    async def principal():
        db = open_engine()
        try:
            return await McpAccessService(lambda: SqlUnitOfWork(db), clock, 300).authenticate(token)
        finally:
            await db.dispose()

    assert asyncio.run(principal()).scopes == {"refund:read"}
    client.cookies.clear()
    client.cookies.set("rd_session", owner_cookie)
    assert (
        client.post("/api/tenant/members/a-support/remove", headers=owner_headers).status_code
        == 200
    )
    client.cookies.clear()
    client.cookies.set("rd_session", session)
    assert client.get("/api/auth/me").status_code == 401
    with pytest.raises(BusinessError, match="UNAUTHENTICATED"):
        asyncio.run(principal())
    with engine.connect() as conn:
        assert (
            conn.scalar(
                text("SELECT count(*) FROM memberships WHERE tenant_id='a' AND user_id='a-support'")
            )
            > 0
        )


def test_admin_may_manage_peers_but_cannot_change_self_or_replace_owner(environment):
    client, _, _ = environment
    ids = signup(client).json()
    owner = login(client, ids["user_id"], ids["tenant_id"])
    first = invite(client, owner, "陈明", [], admin=True)
    activate(client, first["activation_token"])
    admin = login(client, first["user_id"], ids["tenant_id"])
    second = invite(client, admin, "周宁", ["auditor"])
    path = "/api/tenant/members/"
    assert (
        client.post(
            path + second["user_id"] + "/roles",
            headers=admin,
            json={"admin": True, "roles": ["auditor", "supervisor"]},
        ).status_code
        == 200
    )
    assert (
        client.post(
            path + first["user_id"] + "/roles", headers=admin, json={"roles": ["supervisor"]}
        ).status_code
        == 409
    )
    assert client.post(path + ids["user_id"] + "/remove", headers=admin).status_code == 409
    assert (
        client.post(
            path + ids["user_id"] + "/roles", headers=admin, json={"admin": True, "roles": []}
        ).status_code
        == 409
    )
    assert (
        client.post(
            path + ids["user_id"] + "/roles", headers=admin, json={"roles": ["support"]}
        ).status_code
        == 200
    )
    login(client, ids["user_id"], ids["tenant_id"])
    assert set(client.get("/api/auth/me").json()["roles"]) == {"owner", "support"}


def test_parallel_registration_reuses_one_tenant(environment):
    _, engine, clock = environment
    key = str(uuid4())

    async def race():
        db = open_engine()
        service = TenantService(lambda: SqlUnitOfWork(db), clock, ScryptPasswords())
        try:
            return await asyncio.gather(
                *(service.register("星河", "张敏", PASSWORD, key, []) for _ in range(3))
            )
        finally:
            await db.dispose()

    ids = asyncio.run(race())
    assert ids == [ids[0]] * 3
    with engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM tenant_registrations")) == 1
        assert c.scalar(text("SELECT count(*) FROM member_profiles WHERE management='owner'")) == 1


def test_removal_preserves_independent_tenant_access(environment):
    client, engine, _ = environment
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO memberships VALUES ('b','a-support','auditor')"))
    headers = legacy_owner(environment)
    assert client.post("/api/tenant/members/a-support/remove", headers=headers).status_code == 200
    assert (
        client.post(
            "/api/auth/login",
            headers=PUBLIC,
            json={"tenant_id": "a", "user_id": "a-support", "password": PASSWORD},
        ).status_code
        == 401
    )
    login(client, "a-support", "b")
    assert client.get("/api/auth/me").json() == {
        "tenant_id": "b",
        "user_id": "a-support",
        "roles": ["auditor"],
    }


def test_signup_origin_and_role_injection(environment):
    client, _, _ = environment
    body = {"tenant_name": "星河科技", "name": "张敏", "password": PASSWORD}
    key = {"Idempotency-Key": str(uuid4())}
    assert client.post("/api/tenants", headers=key, json=body).status_code == 403
    assert (
        client.post(
            "/api/tenants",
            headers={**key, **PUBLIC, "Origin": "https://foreign.invalid"},
            json=body,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/tenants", headers={**key, **PUBLIC}, json={**body, "user_id": "a-support"}
        ).status_code
        == 422
    )
    assert client.post("/api/tenants", headers={**key, **PUBLIC}, json=body).status_code == 201
    assert (
        client.post(
            "/api/tenants", headers={**key, **PUBLIC}, json={**body, "roles": ["support"]}
        ).status_code
        == 409
    )
