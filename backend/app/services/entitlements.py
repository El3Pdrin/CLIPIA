"""Permissões por plano, verificadas SEMPRE no backend (rotas e create_job).

- Sem plano: FREE_PLAN_TOOLS (AI Clips e o básico do Estúdio YouTube).
- Plano pago: as ferramentas do plano somadas às gratuitas. Planos antigos (legacy) liberam tudo.
- A assinatura só conta depois do primeiro pagamento confirmado (current_period_end definido).
- Tolerância: até SUBSCRIPTION_GRACE_DAYS após o fim do período pago o acesso segue normal; depois, novas
  gerações e qualquer gasto de créditos ficam bloqueados (projetos e conteúdos continuam acessíveis).
- PLAN_ACCESS_ENFORCED=0 desliga a verificação (comportamento anterior: tudo liberado).
"""
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Forbidden
from app.models import User, utcnow
from app.services import pricing

TOOLS = {
    "clips": "AI Clips",
    "youtube_basic": "Estúdio YouTube (ideias, roteiro, títulos e thumbnails)",
    "youtube_pro": "Estúdio YouTube (produção, estilos e publicação)",
    "batch": "Produções em lote",
    "stories": "AI Video 3D",
    "characters": "Personagens personalizados",
    "factory": "AI Video Factory",
}
JOB_TOOL = {
    "clips_import": "clips", "clips_process": "clips", "clips_render": "clips",
    "story_script": "stories", "story_generate": "stories", "story_edit": "stories",
    "yt_idea_analysis": "youtube_basic", "yt_script": "youtube_basic", "yt_script_tool": "youtube_basic",
    "yt_metadata": "youtube_basic", "yt_thumbnail": "youtube_basic",
    "yt_style_analysis": "youtube_pro", "yt_produce": "youtube_pro", "yt_auto": "youtube_pro", "yt_scene_image": "youtube_pro",
}
LEGACY_PLAN_IDS = pricing.LEGACY_PLAN_IDS


class PlanRequired(Forbidden):
    code = "plan_required"

    def __init__(self, tool: str):
        super().__init__(f"{TOOLS.get(tool, tool)} não está incluído no seu plano. Faça upgrade para usar.")
        self.extra = {"tool": tool}


class PaymentOverdue(Forbidden):
    code = "payment_overdue"

    def __init__(self):
        super().__init__("O pagamento da sua assinatura está em atraso. Regularize para voltar a gerar; "
                         "seus projetos continuam disponíveis.")


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt and dt.tzinfo is None else dt


def enforced() -> bool:
    return bool(pricing.value("PLAN_ACCESS_ENFORCED"))


def free_tools() -> set[str]:
    return {t.strip() for t in get_settings().FREE_PLAN_TOOLS.split(",") if t.strip() in TOOLS}


def plan_tools(plan: dict) -> set[str]:
    if plan.get("legacy") or (not plan.get("tools") and plan.get("id") in LEGACY_PLAN_IDS):
        return set(TOOLS)
    return {t for t in plan.get("tools") or [] if t in TOOLS}


def tools_of_plan_id(plan_id: str) -> set[str]:
    try:
        return plan_tools(pricing.get_plan(plan_id, include_inactive=True))
    except pricing.PricingError:  # plano removido da configuração: antigos mantêm acesso total
        return set(TOOLS) if plan_id in LEGACY_PLAN_IDS else set()


def resolve(db: Session, user: User) -> dict:
    """Estado de acesso: state = free | ok | grace | blocked."""
    from app.services import subscriptions

    sub = subscriptions.current(db, user)
    tools, state, plan_id, end, grace_until = free_tools(), "free", None, None, None
    if sub and sub.status in ("active", "past_due") and sub.current_period_end:
        end = _aware(sub.current_period_end)
        grace_until = end + timedelta(days=pricing.value("SUBSCRIPTION_GRACE_DAYS"))
        now = utcnow()
        state = "ok" if now <= end else "grace" if now <= grace_until else "blocked"
        plan_id = sub.plan_id
        tools |= tools_of_plan_id(sub.plan_id)
    return {"state": state, "tools": tools, "plan_id": plan_id, "paid_through": end,
            "grace_until": grace_until if state in ("grace", "blocked") else None}


def check(db: Session, user: User, tool: str) -> None:
    if not enforced():
        return
    a = resolve(db, user)
    if a["state"] == "blocked":
        raise PaymentOverdue()
    if tool not in a["tools"]:
        raise PlanRequired(tool)


def check_job(db: Session, user: User, job_type: str) -> None:
    tool = JOB_TOOL.get(job_type)
    if tool is None:  # tipo novo sem mapeamento: nunca liberar por omissão
        if enforced():
            raise Forbidden("Operação indisponível no seu plano.", code="plan_required")
        return
    check(db, user, tool)


def serialize(db: Session, user: User) -> dict:
    a = resolve(db, user)
    on = enforced()
    return {"enforced": on, "state": a["state"], "plan_id": a["plan_id"],
            "tools": sorted(a["tools"]) if on else sorted(TOOLS),
            "plan_tools": sorted(a["tools"]),
            "can_generate": not on or a["state"] != "blocked",
            "paid_through": a["paid_through"].isoformat() if a["paid_through"] else None,
            "grace_until": a["grace_until"].isoformat() if a["grace_until"] else None,
            "labels": TOOLS}
