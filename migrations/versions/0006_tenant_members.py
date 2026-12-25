"""Tenant membership lifecycle; keep original grants as historical FK anchors."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE member_profiles (
        tenant_id text REFERENCES tenants, user_id text REFERENCES users,
        management text NOT NULL CHECK(management IN ('owner','admin','member')),
        roles text[] NOT NULL CHECK(roles <@ ARRAY['support','supervisor','auditor']::text[]),
        state text NOT NULL CHECK(state IN ('invited','active','removed')),
        invite_hash text UNIQUE, expires_at timestamptz,
        PRIMARY KEY(tenant_id,user_id),
        CHECK((state='invited')=(invite_hash IS NOT NULL)),
        CHECK((state='invited')=(expires_at IS NOT NULL)),
        CHECK(management<>'owner' OR state='active'))""")
    op.execute(
        "CREATE UNIQUE INDEX one_tenant_owner ON member_profiles(tenant_id) WHERE management='owner'"
    )
    op.execute("""CREATE TABLE tenant_registrations (
        request_key uuid PRIMARY KEY, tenant_id text NOT NULL UNIQUE REFERENCES tenants,
        owner_id text NOT NULL REFERENCES users)""")
    op.execute("""CREATE TABLE member_events (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        tenant_id text NOT NULL REFERENCES tenants, actor text NOT NULL REFERENCES users,
        target text NOT NULL REFERENCES users, action text NOT NULL, occurred_at timestamptz NOT NULL,
        details jsonb NOT NULL)""")
    op.execute("""CREATE VIEW tenant_members AS
        SELECT p.tenant_id,p.user_id,u.display_name,u.enabled,p.management,p.roles,p.state
        FROM member_profiles p JOIN users u ON u.id=p.user_id
        UNION ALL
        SELECT m.tenant_id,m.user_id,u.display_name,u.enabled,'member',array_agg(m.role ORDER BY m.role),'active'
        FROM memberships m JOIN users u ON u.id=m.user_id
        WHERE NOT EXISTS(SELECT 1 FROM member_profiles p
            WHERE (p.tenant_id,p.user_id)=(m.tenant_id,m.user_id))
        GROUP BY m.tenant_id,m.user_id,u.id""")


def downgrade() -> None:
    raise RuntimeError("Use a reviewed forward repair or restore a pre-upgrade backup")
