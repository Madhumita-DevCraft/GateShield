"""API-key generation, HMAC-SHA256 hashing, verification, and revocation."""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

KEY_PREFIX = "gs_live_"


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


class ApiKeyService:
    """In-memory API-key registry with hashed storage and revocation."""

    def __init__(self, hash_secret: str) -> None:
        self._hash_secret = hash_secret
        self._clients_by_id: dict[str, ApiClientRecord] = {}
        self._id_by_hash: dict[str, str] = {}

    def create_client(self, name: str) -> tuple[ApiClientRecord, str]:
        """Create a new client and return (record, plaintext_api_key_once)."""
        raw_key = generate_api_key()
        key_hash = hash_api_key(raw_key, self._hash_secret)
        client_id = f"cli_{uuid.uuid4().hex[:12]}"
        record = ApiClientRecord(
            client_id=client_id,
            name=name.strip(),
            key_prefix=raw_key[:14],
            key_hash=key_hash,
            is_active=True,
            created_at=datetime.now(UTC),
        )
        self._clients_by_id[client_id] = record
        self._id_by_hash[key_hash] = client_id
        return record, raw_key

    def verify_key(self, raw_key: str) -> ApiClientRecord | None:
        """Verify a raw API key in constant time; return active record or None."""
        if not raw_key:
            return None
        candidate_hash = hash_api_key(raw_key, self._hash_secret)
        client_id = self._id_by_hash.get(candidate_hash)
        if client_id is None:
            return None
        record = self._clients_by_id.get(client_id)
        if record is None or not hmac.compare_digest(record.key_hash, candidate_hash):
            return None
        if not record.is_active:
            return None
        return record

    def revoke_client(self, client_id: str) -> ApiClientRecord | None:
        """Revoke an existing client's API key."""
        record = self._clients_by_id.get(client_id)
        if record is None:
            return None
        record.is_active = False
        record.revoked_at = datetime.now(UTC)
        return record

    def list_clients(self) -> list[ApiClientRecord]:
        """Return all registered client records."""
        return list(self._clients_by_id.values())
