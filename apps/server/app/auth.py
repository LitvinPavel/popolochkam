"""Authentication helpers for PoPoLochkam backend.

Supports local HS256 JWT tokens backed by PostgreSQL `users` table
and static Bearer API_TOKEN / API_SECRET_KEY fallback for Shortcuts / local dev.
"""

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import secrets
import time
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .deps import get_db
from .models import User

security = HTTPBearer(auto_error=False)

ACCESS_TOKEN_TTL_SEC = 60 * 60 * 2  # 2 hours
REFRESH_TOKEN_TTL_SEC = 60 * 60 * 24 * 30  # 30 days


@dataclass(frozen=True)
class AuthUser:
    user_id: str | None
    email: str | None = None
    role: str = "user"
    is_legacy_token: bool = False


def get_superadmin_emails() -> set[str]:
    raw = (os.getenv("SUPERADMIN_EMAILS") or "").strip()
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def resolve_user_role(email: str | None, db_role: str | None = None) -> str:
    if (db_role or "").strip().lower() == "superadmin":
        return "superadmin"
    normalized_email = (email or "").strip().lower()
    if normalized_email and normalized_email in get_superadmin_emails():
        return "superadmin"
    return "user"


def _get_static_api_token() -> str:
    return (os.getenv("API_TOKEN") or os.getenv("API_SECRET_KEY") or "").strip()


def _get_jwt_secret() -> str:
    secret = (
        os.getenv("JWT_SECRET")
        or os.getenv("API_SECRET_KEY")
        or os.getenv("API_TOKEN")
        or ""
    ).strip()
    if secret:
        return secret
    # Fallback derived from DATABASE_URL so tokens stay stable across restarts in single-instance setups
    db_url = os.getenv("DATABASE_URL", "popolochkam-dev-secret")
    return hashlib.sha256(f"popolochkam-jwt:{db_url}".encode("utf-8")).hexdigest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(raw: str) -> bytes:
    padding = "=" * (-len(raw) % 4)
    return base64.urlsafe_b64decode(raw + padding)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1)
    return f"scrypt${salt}${_b64url_encode(dk)}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt, expected_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1)
        return hmac.compare_digest(_b64url_encode(dk), expected_b64)
    except Exception:
        return False


def create_jwt_token(
    user_id: str,
    email: str,
    *,
    role: str = "user",
    token_type: str = "access",
    ttl_sec: int = ACCESS_TOKEN_TTL_SEC,
    token_version: int = 1,
) -> tuple[str, int]:
    now = int(time.time())
    exp = now + ttl_sec
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload = _b64url_encode(
        json.dumps(
            {
                "sub": user_id,
                "email": email,
                "role": role,
                "type": token_type,
                "ver": token_version,
                "iat": now,
                "exp": exp,
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(_get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}", exp


def decode_jwt_token(token: str, expected_type: str | None = "access") -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization token",
        )
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(_get_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token signature") from exc

    if not hmac.compare_digest(actual_sig, expected_sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token signature")

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token payload") from exc

    if int(payload.get("exp") or 0) <= int(time.time()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    if expected_type and payload.get("type") != expected_type:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")

    return payload


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> AuthUser:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization token",
        )

    token = credentials.credentials.strip()
    static_token = _get_static_api_token()
    if static_token and token == static_token:
        owner_id = (os.getenv("DEFAULT_USER_ID") or "").strip() or None
        return AuthUser(user_id=owner_id, role="user", is_legacy_token=True)

    payload = decode_jwt_token(token, expected_type="access")
    user_id = str(payload.get("sub") or "").strip()
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User ID missing in token")

    try:
        user_uuid = UUID(user_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user ID in token") from exc

    row = (
        await db.execute(
            select(User.token_version, User.role, User.email).where(User.id == user_uuid)
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account no longer exists")

    db_token_version, db_role, db_email = row
    token_ver = int(payload.get("ver") or 1)
    if token_ver != int(db_token_version or 1):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked")

    effective_email = db_email or payload.get("email")
    return AuthUser(
        user_id=user_id,
        email=effective_email,
        role=resolve_user_role(effective_email, db_role),
        is_legacy_token=False,
    )


async def require_superadmin(
    current_user: AuthUser = Depends(get_current_user),
) -> AuthUser:
    if current_user.is_legacy_token or not current_user.user_id or current_user.role != "superadmin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ разрешён только для роли superadmin",
        )
    return current_user
