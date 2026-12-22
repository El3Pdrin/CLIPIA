"""Onboarding de boas-vindas.

O registro com required=True nasce junto com o cadastro. Conta sem registro (anterior ao recurso) nunca é interrompida;
se ela salvar preferências em Configurações, o registro é criado com required=False.
"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import User, UserOnboarding, utcnow
from app.schemas import OnboardingAnswers

REQUIRED_ANSWERS = {"usage": "como pretende utilizar o CLIPIA", "goals": "o que deseja criar",
                    "tools": "as ferramentas de interesse", "difficulty": "sua maior dificuldade"}


def get(db: Session, user_id) -> UserOnboarding | None:
    return db.scalar(select(UserOnboarding).where(UserOnboarding.user_id == user_id))


def pending(db: Session, user_id) -> bool:
    row = get(db, user_id)
    return bool(row and row.required and row.completed_at is None)


def payload(row: UserOnboarding | None, user: User) -> dict:
    return {"pending": bool(row and row.required and row.completed_at is None), "step": row.step if row else 1,
            "answers": OnboardingAnswers.model_validate(row.answers if row else {}),
            "completed_at": row.completed_at if row else None, "terms_accepted_at": user.terms_accepted_at}


def save(db: Session, user: User, step: int | None, answers: OnboardingAnswers | None) -> UserOnboarding:
    row = get(db, user.id)
    if row is None:
        row = UserOnboarding(user_id=user.id, required=False)
        db.add(row)
        try:
            db.flush()
        except IntegrityError:  # duas abas salvando ao mesmo tempo
            db.rollback()
            row = get(db, user.id)
    if step is not None:
        row.step = step
    if answers is not None:
        # só os campos enviados mudam; as demais respostas são preservadas
        merged = {**(row.answers or {}), **answers.model_dump(exclude_unset=True)}
        if merged.get("source") != "outro":
            merged["source_other"] = None
        row.answers = merged
    db.commit()
    return row


def complete(db: Session, user: User, accept_terms: bool) -> UserOnboarding:
    row = get(db, user.id)
    if row is None:
        raise HTTPException(409, "Não há onboarding pendente nesta conta")
    if row.completed_at is not None:
        return row
    missing = [label for key, label in REQUIRED_ANSWERS.items() if not (row.answers or {}).get(key)]
    if missing:
        raise HTTPException(422, f"Falta responder: {', '.join(missing)}")
    if user.terms_accepted_at is None:  # o aceite do cadastro continua valendo e nunca é sobrescrito
        if not accept_terms:
            raise HTTPException(422, "É necessário aceitar os termos de uso")
        user.terms_accepted_at = utcnow()
    row.completed_at = utcnow()
    db.commit()
    return row
