from sqlalchemy.orm import Session

from app.models import AdminAuditLog


def audit(db: Session, *, actor_id, action: str, target_type: str, target_id=None, reason=None, data=None, ip=None):
    db.add(
        AdminAuditLog(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id else None,
            reason=reason,
            data=data or {},
            ip=ip,
        )
    )
