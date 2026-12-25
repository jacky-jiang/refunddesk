"""Revocable, audience-bound MCP credentials linked to login sessions."""
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE mcp_access_tokens (
        token_hash text PRIMARY KEY,
        session_token_hash text NOT NULL REFERENCES auth_sessions(token_hash) ON DELETE CASCADE,
        user_id text NOT NULL REFERENCES users(id),
        tenant_id text NOT NULL REFERENCES tenants(id),
        audience text NOT NULL CHECK (audience = 'refunddesk-mcp'),
        scopes text[] NOT NULL CHECK (
            cardinality(scopes) > 0 AND
            scopes <@ ARRAY['refund:read','refund:create','refund:cancel']::text[] AND
            array_position(scopes, NULL) IS NULL),
        created_at timestamptz NOT NULL,
        expires_at timestamptz NOT NULL CHECK (expires_at > created_at),
        revoked_at timestamptz
    )""")
    op.execute('CREATE INDEX mcp_tokens_session ON mcp_access_tokens(session_token_hash)')
    op.execute('CREATE INDEX mcp_tokens_expiry ON mcp_access_tokens(expires_at)')


def downgrade() -> None:
    raise RuntimeError('MCP rollback requires a compatible application or reviewed recovery plan')
