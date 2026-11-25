"""Validated at point of use so a liveness probe never opens the database."""
import os
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

from dotenv import load_dotenv


def load_environment() -> None:
    """Load the working directory's .env once at startup; process values win."""
    load_dotenv(Path.cwd() / ".env", override=False, interpolate=False)


load_environment()


def database_schema() -> str:
    schema = os.getenv("DB_SCHEMA", "refunddesk")
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema) or schema.startswith("pg_"):
        raise ValueError("DB_SCHEMA must be a lowercase PostgreSQL identifier outside pg_ schemas")
    return schema


def database_options(*, migration: bool = False) -> tuple[str, dict[str, str | int]]:
    url = (os.getenv("MIGRATION_DATABASE_URL") if migration else None) or os.getenv("DATABASE_URL")
    if not url:
        host = os.getenv("DB_HOST")
        password = os.getenv("DB_PASSWORD")
        if not host or not password:
            raise ValueError("Set DB_HOST and DB_PASSWORD, or DATABASE_URL")
        if any(char in host for char in "/@?#[]") or any(char.isspace() for char in host):
            raise ValueError("DB_HOST must be an IP address or hostname without a port or URL")
        try:
            port = int(os.getenv("DB_PORT", "5432"))
        except ValueError:
            raise ValueError("DB_PORT must be an integer between 1 and 65535") from None
        if not 1 <= port <= 65535:
            raise ValueError("DB_PORT must be an integer between 1 and 65535")
        user = os.getenv("DB_USER", "yijiang")
        database = os.getenv("DB_NAME", "helloagents")
        if not user or not database:
            raise ValueError("DB_USER and DB_NAME must not be empty")
        authority = f"[{host}]" if ":" in host else host
        url = (f"postgresql+psycopg://{quote(user, safe='')}:{quote(password, safe='')}"
               f"@{authority}:{port}/{quote(database, safe='')}")
    parts = urlsplit(url)
    if parts.scheme != "postgresql+psycopg" or not parts.hostname or not parts.path.strip("/"):
        raise ValueError("Expected a PostgreSQL psycopg URL with hostname and database")
    if parts.query or parts.fragment:
        raise ValueError("Use DB_SSLMODE and DB_SSL_ROOT_CERT; percent-encode password characters")
    mode = os.getenv("DB_SSLMODE", "verify-full")
    options: dict[str, str | int] = {"sslmode": mode, "connect_timeout": 4,
                                     "options": f"-csearch_path={database_schema()},pg_catalog"}
    if mode == "verify-full":
        ca = os.getenv("DB_SSL_ROOT_CERT")
        if not ca or not Path(ca).is_file():
            raise ValueError("Set DB_SSL_ROOT_CERT to a readable provider CA file")
        options["sslrootcert"] = ca
    elif mode not in {"disable", "require"}:
        raise ValueError("Choose verify-full, require, or disable")
    return url, options


def payment_database_schema() -> str:
    schema = os.getenv('PAYMENT_DB_SCHEMA', 'refund')
    if not re.fullmatch(r'[a-z_][a-z0-9_]{0,62}', schema) or schema.startswith('pg_'):
        raise ValueError('PAYMENT_DB_SCHEMA must be a lowercase PostgreSQL identifier outside pg_ schemas')
    return schema


def payment_database_options() -> tuple[str, dict[str, str | int]]:
    """Payment settings use a separate DB, with optional shared instance credentials."""
    url = os.getenv('PAYMENT_DATABASE_URL')
    if not url:
        host = os.getenv('PAYMENT_DB_HOST') or os.getenv('DB_HOST')
        password = os.getenv('PAYMENT_DB_PASSWORD') or os.getenv('DB_PASSWORD')
        if not host or not password:
            raise ValueError('Set PAYMENT_DB_HOST and PAYMENT_DB_PASSWORD (or DB_HOST and DB_PASSWORD), or PAYMENT_DATABASE_URL')
        if any(char in host for char in '/@?#[]') or any(char.isspace() for char in host):
            raise ValueError('PAYMENT_DB_HOST must be a hostname or IP address without a port')
        try:
            port = int(os.getenv('PAYMENT_DB_PORT') or os.getenv('DB_PORT') or '5432')
        except ValueError:
            raise ValueError('PAYMENT_DB_PORT must be an integer between 1 and 65535') from None
        if not 1 <= port <= 65535:
            raise ValueError('PAYMENT_DB_PORT must be an integer between 1 and 65535')
        user = os.getenv('PAYMENT_DB_USER') or os.getenv('DB_USER', 'yijiang')
        database = os.getenv('PAYMENT_DB_NAME', 'refunddesk_payment')
        if not user or not database:
            raise ValueError('PAYMENT_DB_USER and PAYMENT_DB_NAME must not be empty')
        authority = f'[{host}]' if ':' in host else host
        url = (f"postgresql+psycopg://{quote(user, safe='')}:{quote(password, safe='')}"
               f"@{authority}:{port}/{quote(database, safe='')}")
    parts = urlsplit(url)
    if parts.scheme != 'postgresql+psycopg' or not parts.hostname or not parts.path.strip('/') or parts.fragment:
        raise ValueError('Expected a PostgreSQL psycopg payment URL with hostname and database')
    # URL query parameters remain supported for existing deployments.
    from urllib.parse import parse_qs
    query = parse_qs(parts.query)
    mode = os.getenv('PAYMENT_DB_SSLMODE') or os.getenv('DB_SSLMODE') or 'verify-full'
    options: dict[str, str | int] = {'connect_timeout': 4,
        'options': f'-csearch_path={payment_database_schema()},pg_catalog'}
    if 'options' in query:
        raise ValueError('Configure payment search path with PAYMENT_DB_SCHEMA, not URL options')
    if 'sslmode' not in query:
        options['sslmode'] = mode
        if mode == 'verify-full':
            ca = os.getenv('PAYMENT_DB_SSL_ROOT_CERT') or os.getenv('DB_SSL_ROOT_CERT')
            if not ca or not Path(ca).is_file():
                raise ValueError('Set PAYMENT_DB_SSL_ROOT_CERT or DB_SSL_ROOT_CERT to a readable provider CA file')
            options['sslrootcert'] = ca
        elif mode not in {'disable', 'require'}:
            raise ValueError('Choose verify-full, require, or disable for PAYMENT_DB_SSLMODE')
    return url, options


def mcp_token_ttl() -> int:
    value = int(os.getenv('MCP_TOKEN_TTL_SECONDS', '300'))
    if not 1 <= value <= 300:
        raise ValueError('MCP_TOKEN_TTL_SECONDS must be between 1 and 300')
    return value
