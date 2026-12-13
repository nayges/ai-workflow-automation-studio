from sqlalchemy.orm import Session

from ..models import AuditEvent


def record(s: Session, org_id: str, actor_id: str | None, action: str, entity_type: str, entity_id, detail: dict | None = None) -> None:
    s.add(AuditEvent(org_id=org_id, actor_id=actor_id, action=action, entity_type=entity_type, entity_id=str(entity_id),
                     detail=detail or {}))
