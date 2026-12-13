"""Middleware, password hashing and JWT authentication with role checks."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from .config import Settings, get_settings
from .db import get_session
from .models import User


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window per-IP limiter (in-memory, single instance). Login endpoints get a stricter limit."""

    def __init__(self, app, limit_per_minute: int, login_limit_per_minute: int):
        super().__init__(app)
        self.limit, self.login_limit = limit_per_minute, login_limit_per_minute
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api") or path == "/api/health":
            return await call_next(request)
        is_login = path.startswith("/api/auth/") and request.method == "POST"
        limit = self.login_limit if is_login else self.limit
        key = f"{'login' if is_login else 'api'}:{request.client.host if request.client else 'unknown'}"
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= limit:
                return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429,
                                    headers={"Retry-After": str(int(60 - (now - q[0])) + 1)})
            q.append(now)
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        response.headers.setdefault("Cache-Control", "no-store")
        return response


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, max_bytes: int):
        super().__init__(app)
        self.max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next):
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > self.max_bytes:
            return JSONResponse({"detail": "Request body too large"}, status_code=413)
        return await call_next(request)


# ---- passwords (PBKDF2-HMAC-SHA256, stdlib only) ----
def hash_password(password: str, iterations: int) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, it, salt, dk = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(it))
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


# ---- JWT ----
@dataclass(frozen=True)
class Actor:
    id: str
    name: str
    role: str
    org_id: str


def issue_token(user: User, settings: Settings) -> tuple[str, int]:
    secret = settings.signing_secret()
    if not secret:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Server misconfigured: JWT_SECRET (32+ chars) is required")
    now = datetime.now(timezone.utc)
    ttl = settings.jwt_ttl_minutes * 60
    claims = {"sub": user.id, "org": user.org_id, "role": user.role, "iss": settings.jwt_issuer,
              "iat": int(now.timestamp()), "exp": int((now + timedelta(seconds=ttl)).timestamp())}
    return jwt.encode(claims, secret, algorithm="HS256"), ttl


def current_actor(authorization: str | None = Header(default=None), settings: Settings = Depends(get_settings),
                  session: Session = Depends(get_session)) -> Actor:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    secret = settings.signing_secret()
    if not secret:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Server misconfigured: JWT_SECRET (32+ chars) is required")
    try:
        claims = jwt.decode(authorization[7:].strip(), secret, algorithms=["HS256"], issuer=settings.jwt_issuer,
                            options={"require": ["sub", "exp", "iat", "iss"]})
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token",
                            headers={"WWW-Authenticate": "Bearer"}) from exc
    user = session.get(User, str(claims["sub"])[:40])
    if user is None or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown or inactive user")
    # Role and organisation are read from the database, so a role change takes effect immediately.
    return Actor(user.id, user.name, user.role, user.org_id)


def roles(*allowed: str):
    def dep(actor: Actor = Depends(current_actor)) -> Actor:
        if actor.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Role '{actor.role}' may not perform this action")
        return actor
    return dep


ANY = ("admin", "builder", "approver", "viewer")
BUILDERS = ("admin", "builder")
APPROVERS = ("admin", "approver")
ADMINS = ("admin",)
