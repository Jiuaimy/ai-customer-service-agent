from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Request
from pwdlib import PasswordHash

from .core import fail
from .database import User

passwords = PasswordHash.recommended()
DUMMY_HASH = passwords.hash("unused-timing-protection-password")


@dataclass(frozen=True)
class Principal:
    user_id: str


def issue_token(user_id, settings):
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": user_id, "iat": now, "exp": now + timedelta(minutes=30),
         "iss": "customer-service", "aud": "customer-service-api"},
        settings.jwt_secret, algorithm="HS256",
    )


def authenticate(request: Request) -> Principal:
    header = request.headers.get("authorization")
    token = request.cookies.get("access_token")
    if header:
        if not header.startswith("Bearer "):
            fail(401, "AUTH_INVALID")
        token = header[7:]
    if not token:
        fail(401, "AUTH_REQUIRED")
    try:
        claims = jwt.decode(
            token, request.app.state.settings.jwt_secret, algorithms=["HS256"],
            issuer="customer-service", audience="customer-service-api",
            options={"require": ["sub", "exp", "iat", "iss", "aud"]},
        )
    except jwt.InvalidTokenError:
        fail(401, "AUTH_INVALID")
    with request.app.state.sessions() as db:
        if not db.get(User, claims["sub"]):
            fail(401, "AUTH_INVALID")
    return Principal(claims["sub"])
