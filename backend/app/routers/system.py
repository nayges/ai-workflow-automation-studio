"""Health, meta, authentication, overview dashboard and audit log."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_session
from ..models import AuditEvent, Organization, User
from ..schemas import DemoLoginIn, LoginIn
from ..security import ADMINS, ANY, Actor, issue_token, roles, verify_password

router = APIRouter(prefix="/api", tags=["system"])
DISCLAIMER = "Portfolio demo. All organizations, people and figures are synthetic. Not professional advice."


@router.get("/health")
def health(session: Session = Depends(get_session)):
    session.execute(select(1))
    return {"status": "ok"}


@router.get("/meta")
def meta(settings: Settings = Depends(get_settings), session: Session = Depends(get_session)):
    out = {"app": settings.app_name, "mode": settings.app_mode, "ai_provider": settings.ai_provider, "worker": "in-process asyncio queue",
           "disclaimer": DISCLAIMER, "organizations": []}
    if settings.app_mode == "demo":
        orgs = session.scalars(select(Organization).order_by(Organization.name)).all()
        users = session.scalars(select(User).where(User.active.is_(True)).order_by(User.id)).all()
        order = {"admin": 0, "builder": 1, "approver": 2, "viewer": 3}
        out["organizations"] = [{"id": o.id, "name": o.name, "industry": o.industry, "personas": [
            {"id": u.id, "name": u.name, "role": u.role, "title": u.title}
            for u in sorted((u for u in users if u.org_id == o.id), key=lambda u: order[u.role])]} for o in orgs]
    return out


def _token_response(user: User, settings: Settings, session: Session) -> dict:
    token, ttl = issue_token(user, settings)
    org = session.get(Organization, user.org_id)
    return {"access_token": token, "token_type": "bearer", "expires_in": ttl,
            "user": {"id": user.id, "name": user.name, "role": user.role, "email": user.email, "title": user.title,
                     "org_id": user.org_id, "org_name": org.name if org else ""}}


@router.post("/auth/login")
def login(body: LoginIn, settings: Settings = Depends(get_settings), session: Session = Depends(get_session)):
    user = session.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    return _token_response(user, settings, session)


@router.post("/auth/demo-login")
def demo_login(body: DemoLoginIn, settings: Settings = Depends(get_settings), session: Session = Depends(get_session)):
    if settings.app_mode != "demo":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    user = session.get(User, body.user_id)
    if user is None or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown persona")
    return _token_response(user, settings, session)


@router.get("/auth/me")
def me(actor: Actor = Depends(roles(*ANY)), session: Session = Depends(get_session)):
    u = session.get(User, actor.id)
    org = session.get(Organization, actor.org_id)
    return {"id": u.id, "name": u.name, "role": u.role, "email": u.email, "title": u.title, "org_id": u.org_id,
            "org_name": org.name}


@router.get("/audit")
def audit_log(limit: int = 100, actor: Actor = Depends(roles(*ADMINS)), session: Session = Depends(get_session)):
    rows = session.scalars(select(AuditEvent).where(AuditEvent.org_id == actor.org_id)
                           .order_by(AuditEvent.id.desc()).limit(max(1, min(limit, 500)))).all()
    return [{"id": r.id, "actor_id": r.actor_id, "action": r.action, "entity_type": r.entity_type,
             "entity_id": r.entity_id, "detail": r.detail, "at": r.at} for r in rows]
