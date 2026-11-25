"""Internal MCP authorization; no protocol or persistence dependencies."""
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta

from refunddesk.application.ports import Clock, UowFactory
from refunddesk.application.services import digest
from refunddesk.application.types import McpTokenResult
from refunddesk.domain.refunds import Actor, BusinessError

AUDIENCE = 'refunddesk-mcp'


def scopes_for(actor: Actor) -> frozenset[str]:
    scopes = set[str]()
    if actor.roles & {'support', 'supervisor', 'auditor'}:
        scopes.add('refund:read')
    if 'support' in actor.roles:
        scopes.update({'refund:create', 'refund:cancel'})
    return frozenset(scopes)


@dataclass(frozen=True)
class McpPrincipal:
    actor: Actor
    scopes: frozenset[str]

    def require(self, scope: str) -> None:
        if scope not in self.scopes:
            raise BusinessError('FORBIDDEN')


class McpAccessService:
    def __init__(self, factory: UowFactory, clock: Clock, ttl_seconds: int = 300) -> None:
        if not 1 <= ttl_seconds <= 300:
            raise ValueError('MCP token lifetime must be between 1 and 300 seconds')
        self.factory, self.clock, self.ttl_seconds = factory, clock, ttl_seconds

    async def issue(self, session_token: str, csrf: str | None) -> McpTokenResult:
        async with self.factory() as uow:
            session = await uow.repo.session(digest(session_token))
            now = self.clock.now()
            if session is None or now >= session['expires_at']:
                raise BusinessError('UNAUTHENTICATED')
            if not csrf or not hmac.compare_digest(digest(csrf), session['csrf_hash']):
                raise BusinessError('CSRF_INVALID')
            identity = await uow.repo.identity(session['user_id'], session['tenant_id'])
            if identity is None:
                raise BusinessError('UNAUTHENTICATED')
            actor = Actor(session['tenant_id'], session['user_id'], frozenset(identity['roles']))
            scopes = scopes_for(actor)
            if not scopes:
                raise BusinessError('FORBIDDEN')
            token = secrets.token_urlsafe(32)
            expires = min(now + timedelta(seconds=self.ttl_seconds), session['expires_at'])
            await uow.repo.save_mcp_token({'token_hash': digest(token),
                'session_token_hash': session['token_hash'], 'user_id': actor.user_id,
                'tenant_id': actor.tenant_id, 'audience': AUDIENCE, 'scopes': sorted(scopes),
                'created_at': now, 'expires_at': expires, 'revoked_at': None})
            await uow.commit()
            return {'access_token': token, 'token_type': 'Bearer', 'expires_at': expires,
                    'scope': ' '.join(sorted(scopes))}

    async def authenticate(self, token: str) -> McpPrincipal:
        if not token or len(token) > 128:
            raise BusinessError('UNAUTHENTICATED')
        async with self.factory() as uow:
            record = await uow.repo.mcp_token(digest(token))
            now = self.clock.now()
            if (record is None or record['audience'] != AUDIENCE
                    or record['revoked_at'] is not None or now >= record['expires_at']):
                raise BusinessError('UNAUTHENTICATED')
            session = await uow.repo.session(record['session_token_hash'])
            if (session is None or now >= session['expires_at']
                    or session['user_id'] != record['user_id']
                    or session['tenant_id'] != record['tenant_id']):
                raise BusinessError('UNAUTHENTICATED')
            identity = await uow.repo.identity(session['user_id'], session['tenant_id'])
            if identity is None:
                raise BusinessError('UNAUTHENTICATED')
            actor = Actor(session['tenant_id'], session['user_id'], frozenset(identity['roles']))
            return McpPrincipal(actor, frozenset(record['scopes']) & scopes_for(actor))
