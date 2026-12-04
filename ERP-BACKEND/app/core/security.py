"""Password helpers and verified Supabase/legacy JWT principal resolution."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db_session
from app.models.identity import Business, User

password_hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except Argon2Error:
        return False


def create_access_token(
    user_id: UUID, business_id: UUID, branch_id: UUID | None, expires_minutes: int | None = None
) -> str:
    now = datetime.now(UTC)
    expiry = expires_minutes if expires_minutes is not None else settings.jwt_expiry_minutes
    payload = {
        "sub": str(user_id),
        "business_id": str(business_id),
        "branch_id": str(branch_id) if branch_id else None,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expiry)).timestamp()),
    }
    return jwt.encode(payload, settings.secret_key.get_secret_value(), algorithm="HS256")


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.secret_key.get_secret_value(), algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired access token"
        ) from exc


@lru_cache(maxsize=4)
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, timeout=5)


def _verify_supabase_token(token: str) -> dict:
    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth is not fully configured on the API",
        )
    issuer = f"{settings.supabase_url.rstrip('/')}/auth/v1"
    try:
        signing_key = _jwks_client(f"{issuer}/.well-known/jwks.json").get_signing_key_from_jwt(
            token
        )
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["ES256", "RS256", "EdDSA"],
            audience="authenticated",
            issuer=issuer,
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
    except (jwt.PyJWTError, URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Supabase access token",
        ) from exc
    if claims.get("role") != "authenticated" or not claims.get("email"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Supabase token does not represent an authenticated email user",
        )
    try:
        UUID(str(claims["sub"]))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Supabase subject"
        ) from exc
    return claims


def _fetch_confirmed_supabase_user(token: str) -> dict:
    """Verify the current Auth user; never link accounts using an unverified JWT email."""
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/user"
    request = Request(
        url,
        headers={
            "apikey": settings.supabase_publishable_key,
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=5) as response:
            user = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Supabase user verification failed",
        ) from exc
    if not user.get("email_confirmed_at") or not user.get("email"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A confirmed Supabase email is required to link this ERP account",
        )
    return user


async def current_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required"
        )

    token = credentials.credentials
    if not settings.supabase_url:
        return decode_access_token(token)

    claims = await asyncio.to_thread(_verify_supabase_token, token)
    subject = str(claims["sub"])
    user = await session.scalar(
        select(User)
        .join(Business, Business.id == User.business_id)
        .where(
            User.supabase_user_id == subject,
            User.active.is_(True),
            Business.active.is_(True),
        )
    )

    if user is None:
        verified_user = await asyncio.to_thread(_fetch_confirmed_supabase_user, token)
        if str(verified_user.get("id")) != subject:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Supabase identity does not match the access token",
            )
        email = str(verified_user["email"]).strip().lower()
        matches = list(
            (
                await session.scalars(
                    select(User)
                    .join(Business, Business.id == User.business_id)
                    .where(
                        User.email == email,
                        User.active.is_(True),
                        Business.active.is_(True),
                    )
                )
            ).all()
        )
        if len(matches) != 1:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "ERP account mapping is missing or ambiguous; "
                    "an administrator must link this Supabase identity"
                ),
            )
        user = matches[0]
        if user.supabase_user_id and user.supabase_user_id != subject:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="ERP account is already linked to another Supabase identity",
            )
        user.supabase_user_id = subject
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            linked_user = await session.scalar(
                select(User).where(
                    User.supabase_user_id == subject,
                    User.active.is_(True),
                )
            )
            if linked_user is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="ERP identity was linked concurrently; retry authentication",
                ) from exc
            user = linked_user

    return {
        "sub": str(user.id),
        "business_id": str(user.business_id),
        "branch_id": str(user.branch_id) if user.branch_id else None,
        "auth_provider": "supabase",
        "auth_sub": subject,
        "email": user.email,
    }
