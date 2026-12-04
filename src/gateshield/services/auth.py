"""API-key generation, HMAC-SHA256 hashing, PostgreSQL persistence, and revocation."""

import hashlib
import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from gateshield.db.models import ApiClient

KEY_PREFIX = "gs_live_"
logger = logging.getLogger("gateshield.auth")


class AuthBackendUnavailableError(RuntimeError):
    """Raised when the authentication database cannot be reached."""


def generate_api_key() -> str:
    """Generate a cryptographically random API key."""
    return f"{KEY_PREFIX}{secrets.token_urlsafe(32)}"


def hash_api_key(raw_key: str, secret: str) -> str:
    """Compute a keyed HMAC-SHA256 digest of an API key."""
    return hmac.new(
        secret.encode("utf-8"),
        raw_key.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


@dataclass
class ApiClientRecord:
    """Stored API client metadata; never holds the plaintext API key."""

    client_id: str
    name: str
    key_prefix: str
    key_hash: str
    is_active: bool
    created_at: datetime
    revoked_at: datetime | None = None

    @classmethod
    def from_model(cls, row: ApiClient) -> "ApiClientRecord":
        return cls(
            client_id=row.client_id,
            name=row.name,
            key_prefix=row.key_prefix,
            key_hash=row.key_hash,
            is_active=row.is_active,
            created_at=row.created_at,
            revoked_at=row.revoked_at,
        )


class ApiKeyService:
    """Database-backed API-key registry with HMAC-SHA256 hashed storage and revocation."""

    def __init__(
        self,
        hash_secret: str,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._hash_secret = hash_secret
        self._session_factory = session_factory

    async def create_client(self, name: str) -> tuple[ApiClientRecord, str]:
        """Create a new client in the database and return (record, plaintext_api_key_once)."""
        raw_key = generate_api_key()
        key_hash = hash_api_key(raw_key, self._hash_secret)
        client_id = f"cli_{uuid.uuid4().hex[:12]}"
        row = ApiClient(
            client_id=client_id,
            name=name.strip(),
            key_prefix=raw_key[:14],
            key_hash=key_hash,
            is_active=True,
        )
        try:
            async with self._session_factory() as session:
                session.add(row)
                await session.commit()
                await session.refresh(row)
        except (SQLAlchemyError, OSError, RuntimeError) as exc:
            logger.error("auth.db_write_failed", extra={"error": str(exc)})
            raise AuthBackendUnavailableError(
                "Authentication service temporarily unavailable."
            ) from exc
        return ApiClientRecord.from_model(row), raw_key

    async def verify_key(self, raw_key: str) -> ApiClientRecord | None:
        """Verify a raw API key in constant time against the database."""
        if not raw_key:
            return None
        candidate_hash = hash_api_key(raw_key, self._hash_secret)
        try:
            async with self._session_factory() as session:
                row = await session.scalar(
                    select(ApiClient).where(ApiClient.key_hash == candidate_hash)
                )
        except (SQLAlchemyError, OSError, RuntimeError) as exc:
            logger.error("auth.db_unavailable", extra={"error": str(exc)})
            raise AuthBackendUnavailableError(
                "Authentication service temporarily unavailable."
            ) from exc

        if row is None or not hmac.compare_digest(row.key_hash, candidate_hash):
            return None
        if not row.is_active:
            return None
        return ApiClientRecord.from_model(row)

    async def revoke_client(self, client_id: str) -> ApiClientRecord | None:
        """Revoke an existing client's API key in the database."""
        try:
            async with self._session_factory() as session:
                row = await session.scalar(
                    select(ApiClient).where(ApiClient.client_id == client_id)
                )
                if row is None:
                    return None
                row.is_active = False
                row.revoked_at = datetime.now(UTC)
                await session.commit()
                await session.refresh(row)
        except (SQLAlchemyError, OSError, RuntimeError) as exc:
            logger.error("auth.db_write_failed", extra={"error": str(exc)})
            raise AuthBackendUnavailableError(
                "Authentication service temporarily unavailable."
            ) from exc
        return ApiClientRecord.from_model(row)

    async def list_clients(self) -> list[ApiClientRecord]:
        """Return all registered client records from the database."""
        try:
            async with self._session_factory() as session:
                rows = (
                    await session.scalars(
                        select(ApiClient).order_by(
                            ApiClient.created_at.desc(),
                            ApiClient.id.desc(),
                        )
                    )
                ).all()
        except (SQLAlchemyError, OSError, RuntimeError) as exc:
            logger.error("auth.db_unavailable", extra={"error": str(exc)})
            raise AuthBackendUnavailableError(
                "Authentication service temporarily unavailable."
            ) from exc
        return [ApiClientRecord.from_model(row) for row in rows]
