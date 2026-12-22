"""Modelos SQLAlchemy. UUIDs como PK, FKs, índices e constraints.

O ledger (credit_transactions) é imutável: UPDATE/DELETE são bloqueados na
aplicação (listener abaixo) e no PostgreSQL (trigger criada na migração).
"""
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


def uid() -> uuid.UUID:
    return uuid.uuid4()


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), default="user", nullable=False)
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reset_token_hash: Mapped[str | None] = mapped_column(String(128), index=True)
    reset_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    profile: Mapped["UserProfile"] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")
    wallet: Mapped["CreditWallet"] = relationship(back_populates="user", uselist=False)

    __table_args__ = (CheckConstraint("role in ('user','admin')", name="ck_users_role"),)


class UserProfile(TimestampMixin, Base):
    __tablename__ = "user_profiles"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    locale: Mapped[str] = mapped_column(String(10), default="pt-BR", nullable=False)
    marketing_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    username: Mapped[str | None] = mapped_column(String(30), unique=True, index=True)
    bio: Mapped[str | None] = mapped_column(String(300))
    is_public: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    user: Mapped[User] = relationship(back_populates="profile")


class CreditWallet(TimestampMixin, Base):
    __tablename__ = "credit_wallets"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), unique=True, nullable=False)
    balance: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reserved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    user: Mapped[User] = relationship(back_populates="wallet")
    __table_args__ = (
        CheckConstraint("balance >= 0", name="ck_wallet_balance_nonneg"),
        CheckConstraint("reserved >= 0", name="ck_wallet_reserved_nonneg"),
    )


class CreditTransaction(TimestampMixin, Base):
    """Ledger imutável. amount > 0 credita saldo disponível, < 0 debita."""

    __tablename__ = "credit_transactions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    wallet_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("credit_wallets.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False)
    type: Mapped[str] = mapped_column(String(24), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_after: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generation_jobs.id", ondelete="RESTRICT"), index=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id", ondelete="RESTRICT"), index=True)
    reservation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("credit_reservations.id", ondelete="RESTRICT"))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    __table_args__ = (
        CheckConstraint(
            "type in ('purchase','reserve','capture','release','refund','admin_adjust','chargeback','subscription','welcome','expire')",
            name="ck_tx_type",
        ),
        CheckConstraint("balance_after >= 0", name="ck_tx_balance_after_nonneg"),
        Index("ix_tx_user_created", "user_id", "created_at"),
    )


@event.listens_for(CreditTransaction, "before_update")
def _ledger_no_update(*_):
    raise RuntimeError("credit_transactions é imutável")


@event.listens_for(CreditTransaction, "before_delete")
def _ledger_no_delete(*_):
    raise RuntimeError("credit_transactions é imutável")


class CreditReservation(TimestampMixin, Base):
    __tablename__ = "credit_reservations"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    wallet_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("credit_wallets.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("generation_jobs.id", ondelete="RESTRICT"), unique=True, nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="reserved", nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # De quais lotes os créditos saíram ([{lot_id, amount}]); None em reservas anteriores aos lotes.
    allocations: Mapped[list | None] = mapped_column(JSON)
    # Valor efetivamente cobrado (pode ser menor que o reservado quando o custo real é menor).
    captured_amount: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_res_amount_pos"),
        CheckConstraint("status in ('reserved','confirmed','released','refunded')", name="ck_res_status"),
    )


class CreditLot(TimestampMixin, Base):
    """Lote de créditos com origem e validade. A soma de `remaining` dos lotes = saldo disponível da carteira."""

    __tablename__ = "credit_lots"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False)
    wallet_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("credit_wallets.id", ondelete="RESTRICT"), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    remaining: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id", ondelete="RESTRICT"), index=True)
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("subscriptions.id", ondelete="RESTRICT"), index=True)
    cycle_key: Mapped[str | None] = mapped_column(String(100), unique=True)
    __table_args__ = (
        CheckConstraint("source in ('welcome','subscription','addon','admin','refund','legacy')", name="ck_lot_source"),
        CheckConstraint("remaining >= 0 and remaining <= amount", name="ck_lot_remaining"),
        CheckConstraint("amount > 0", name="ck_lot_amount_pos"),
        Index("ix_lot_user_remaining", "user_id", "remaining"),
    )


class BillingCustomer(Base):
    """Cliente do usuário no gateway de pagamento. O CPF/CNPJ fica somente no gateway (não é armazenado aqui)."""

    __tablename__ = "billing_customers"
    __table_args__ = (UniqueConstraint("user_id", "provider", name="uq_billing_customer_user"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    provider_customer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    document_last4: Mapped[str | None] = mapped_column(String(4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WebhookEvent(Base):
    """Eventos de webhook recebidos (idempotência por id do evento + trilha de auditoria)."""

    __tablename__ = "webhook_events"
    __table_args__ = (UniqueConstraint("provider", "event_id", name="uq_webhook_event"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    event_id: Mapped[str] = mapped_column(String(100), nullable=False)
    event: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(64), index=True)
    result: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class BillingRun(Base):
    """Execuções da reconciliação financeira (worker billing): uma linha por rodada (id = id da task)."""

    __tablename__ = "billing_runs"
    __table_args__ = (
        CheckConstraint("status in ('running','success','partial','failed','interrupted')", name="ck_billing_run_status"),
        Index("ix_billing_runs_status_started", "status", "started_at"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errors: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(300))
    worker: Mapped[str | None] = mapped_column(String(120))
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class Payment(TimestampMixin, Base):
    __tablename__ = "payments"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    provider_payment_id: Mapped[str | None] = mapped_column(String(64), index=True)
    provider_preference_id: Mapped[str | None] = mapped_column(String(128))
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    package_id: Mapped[str] = mapped_column(String(32), nullable=False)
    credits: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="BRL", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    provider_status: Mapped[str | None] = mapped_column(String(32))
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    checkout_url: Mapped[str | None] = mapped_column(Text)
    pix_qr_code: Mapped[str | None] = mapped_column(Text)
    pix_qr_code_base64: Mapped[str | None] = mapped_column(Text)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    events: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("subscriptions.id", ondelete="RESTRICT"), index=True)
    billing_cycle: Mapped[str] = mapped_column(String(8), default="monthly", nullable=False)
    bank_slip_url: Mapped[str | None] = mapped_column(Text)
    due_date: Mapped[date | None] = mapped_column(Date)  # vencimento da cobrança no provedor
    # P6: controle da reconciliação (backoff e fila manual). reconcile_state: None = normal, manual = fila manual, done = encerrado
    reconcile_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    next_reconcile_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reconcile_state: Mapped[str | None] = mapped_column(String(16))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_payment_idem"),
        CheckConstraint("reconcile_state is null or reconcile_state in ('manual','done')", name="ck_payment_reconcile_state"),
        Index("ix_payments_reconcile", "provider", "status", "next_reconcile_at"),
        CheckConstraint("status in ('pending','approved','rejected','refunded')", name="ck_payment_status"),
        # credits pode ser 0 somente no upgrade (a diferença de créditos é proporcional e pode arredondar para 0).
        CheckConstraint("amount_cents > 0 and (credits > 0 or (method = 'upgrade' and credits >= 0))",
                        name="ck_payment_positive"),
    )


class VideoProject(TimestampMixin, Base):
    __tablename__ = "video_projects"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False)
    settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    script: Mapped[dict | None] = mapped_column(JSON)
    script_generations: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    thumbnail_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    scenes: Mapped[list["VideoScene"]] = relationship(order_by="VideoScene.index", cascade="all, delete-orphan")
    __table_args__ = (
        CheckConstraint("type in ('clips','stories','youtube')", name="ck_project_type"),
        Index("ix_projects_user_updated", "user_id", "updated_at"),
    )


class VideoAsset(TimestampMixin, Base):
    __tablename__ = "video_assets"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("video_projects.id", ondelete="CASCADE"), index=True)
    scene_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("video_scenes.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # source, clip, image, audio, render, manifest, thumbnail
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_seconds: Mapped[float | None]
    width: Mapped[int | None]
    height: Mapped[int | None]
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    meta: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class VideoScene(TimestampMixin, Base):
    """Cena de uma história ou corte (clip) de um vídeo longo."""

    __tablename__ = "video_scenes"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id", ondelete="CASCADE"), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # story_scene | clip
    index: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(200))
    narration: Mapped[str | None] = mapped_column(Text)
    visual_prompt: Mapped[str | None] = mapped_column(Text)
    caption: Mapped[str | None] = mapped_column(Text)
    start_seconds: Mapped[float | None]
    end_seconds: Mapped[float | None]
    duration_seconds: Mapped[float | None]
    score: Mapped[float | None]
    reframe_x: Mapped[float] = mapped_column(default=0.5, nullable=False)
    character_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    image_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    audio_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    output_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False)
    dirty: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # Estúdio YouTube: tipo de mídia, transição, efeitos e cache da narração por cena
    meta: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}", nullable=False)
    __table_args__ = (UniqueConstraint("project_id", "kind", "index", name="uq_scene_index"),)


class VideoCharacter(TimestampMixin, Base):
    __tablename__ = "video_characters"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    visual_traits: Mapped[str] = mapped_column(Text, default="", nullable=False)
    voice: Mapped[str | None] = mapped_column(String(60))
    reference_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class VideoEdit(TimestampMixin, Base):
    __tablename__ = "video_edits"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    scene_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("video_scenes.id", ondelete="SET NULL"))
    edit_type: Mapped[str] = mapped_column(String(24), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    cost_credits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generation_jobs.id", ondelete="SET NULL"))


class GenerationJob(TimestampMixin, Base):
    __tablename__ = "generation_jobs"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("video_projects.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False)
    stage: Mapped[str] = mapped_column(String(48), default="queued", nullable=False)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_credits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    params: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    logs: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    failure_kind: Mapped[str | None] = mapped_column(String(16))  # technical | user
    refund_status: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    provider_cost_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    output_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_job_idem"),
        CheckConstraint("status in ('queued','running','succeeded','failed','cancelled')", name="ck_job_status"),
        CheckConstraint("refund_status in ('none','pending','refunded','denied')", name="ck_job_refund"),
        Index("ix_jobs_user_created", "user_id", "created_at"),
        Index("ix_jobs_status", "status"),
    )


class ProviderConfig(TimestampMixin, Base):
    """Configuração não-secreta de provedores (chaves ficam só em env)."""

    __tablename__ = "provider_configs"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    kind: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    options: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    cost_per_unit_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    link: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    __table_args__ = (
        Index("ix_notif_user_created", "user_id", "created_at"),
        UniqueConstraint("user_id", "dedupe_key", name="uq_notif_dedupe"),
    )


class AdminAuditLog(TimestampMixin, Base):
    __tablename__ = "admin_audit_logs"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    ip: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (Index("ix_audit_created", "created_at"),)


# ---------------------------------------------------------------- Comunidade
class CommunityCategory(TimestampMixin, Base):
    __tablename__ = "community_categories"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    slug: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class CommunityPost(TimestampMixin, Base):
    """Publicação. Aponta para um asset do projeto do autor; nunca copia nem expõe outros arquivos."""

    __tablename__ = "community_posts"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_projects.id", ondelete="CASCADE"), index=True, nullable=False)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("video_assets.id", ondelete="CASCADE"), unique=True, nullable=False)
    thumbnail_asset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("video_assets.id", ondelete="SET NULL"))
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("community_categories.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # clips | stories
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    visibility: Mapped[str] = mapped_column(String(16), default="public", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    removed_reason: Mapped[str | None] = mapped_column(Text)
    view_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    like_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    comment_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    share_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        CheckConstraint("kind in ('clips','stories','youtube')", name="ck_post_kind"),
        CheckConstraint("visibility in ('public','unlisted','private')", name="ck_post_visibility"),
        CheckConstraint("status in ('active','removed')", name="ck_post_status"),
        CheckConstraint("view_count >= 0 and like_count >= 0 and comment_count >= 0 and share_count >= 0",
                        name="ck_post_counts"),
        Index("ix_posts_feed", "status", "visibility", "created_at"),
        Index("ix_posts_user_created", "user_id", "created_at"),
    )


class CommunityPostView(TimestampMixin, Base):
    """Visualização válida. Única por (post, espectador, janela) — dedupe garantido no banco."""

    __tablename__ = "community_post_views"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("community_posts.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    window: Mapped[int] = mapped_column(Integer, nullable=False)
    watched_seconds: Mapped[float] = mapped_column(default=0, nullable=False)
    __table_args__ = (UniqueConstraint("post_id", "user_id", "window", name="uq_view_window"),)


class CommunityLike(TimestampMixin, Base):
    __tablename__ = "community_likes"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("community_posts.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_like"),)


class CommunityComment(TimestampMixin, Base):
    __tablename__ = "community_comments"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("community_posts.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("community_comments.id", ondelete="CASCADE"), index=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    like_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reply_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("status in ('active','removed')", name="ck_comment_status"),
        Index("ix_comments_post_created", "post_id", "created_at"),
    )


class CommunityCommentLike(TimestampMixin, Base):
    __tablename__ = "community_comment_likes"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    comment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("community_comments.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_comment_like"),)


class CommunityShare(TimestampMixin, Base):
    """Compartilhamento válido. Único por (post, usuário, janela)."""

    __tablename__ = "community_shares"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("community_posts.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    channel: Mapped[str] = mapped_column(String(24), default="link", nullable=False)
    window: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (UniqueConstraint("post_id", "user_id", "window", name="uq_share_window"),)


class CommunityFollow(TimestampMixin, Base):
    __tablename__ = "community_follows"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    follower_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    followee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    __table_args__ = (
        UniqueConstraint("follower_id", "followee_id", name="uq_follow"),
        CheckConstraint("follower_id <> followee_id", name="ck_follow_not_self"),
    )


class CommunityReport(TimestampMixin, Base):
    __tablename__ = "community_reports"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    reporter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    details: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("reporter_id", "target_type", "target_id", name="uq_report_once"),
        CheckConstraint("target_type in ('post','comment')", name="ck_report_target"),
        CheckConstraint("status in ('open','resolved','dismissed')", name="ck_report_status"),
        Index("ix_reports_status_created", "status", "created_at"),
    )


# ---------------------------------------------------------------- Bate-papo
class ChatRoom(TimestampMixin, Base):
    __tablename__ = "chat_rooms"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    slug: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    icon: Mapped[str] = mapped_column(String(32), default="message-circle", nullable=False)
    access: Mapped[str] = mapped_column(String(16), default="public", nullable=False)  # public | readonly
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (CheckConstraint("access in ('public','readonly')", name="ck_room_access"),)


class ChatRoomMember(TimestampMixin, Base):
    __tablename__ = "chat_room_members"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    room_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_rooms.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    __table_args__ = (UniqueConstraint("room_id", "user_id", name="uq_room_member"),)


class ChatMessage(TimestampMixin, Base):
    __tablename__ = "chat_messages"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    room_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_rooms.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reply_to_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("chat_messages.id", ondelete="SET NULL"))
    meta: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # link_preview etc.
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    __table_args__ = (
        CheckConstraint("status in ('active','removed')", name="ck_msg_status"),
        Index("ix_msg_room_created", "room_id", "created_at"),
    )


class ChatMessageReaction(TimestampMixin, Base):
    __tablename__ = "chat_message_reactions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    emoji: Mapped[str] = mapped_column(String(16), nullable=False)
    __table_args__ = (UniqueConstraint("message_id", "user_id", "emoji", name="uq_reaction"),)


class ChatMessageAttachment(TimestampMixin, Base):
    """Upload validado. Fica pendente (message_id nulo) até ser anexado a uma mensagem do mesmo autor."""

    __tablename__ = "chat_message_attachments"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    room_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_rooms.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # image | video
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int | None]
    height: Mapped[int | None]
    original_name: Mapped[str | None] = mapped_column(String(200))
    __table_args__ = (CheckConstraint("kind in ('image','video')", name="ck_attachment_kind"),)


class ChatMessageRead(TimestampMixin, Base):
    """Ponteiro de leitura por usuário/sala (base do contador de não lidas)."""

    __tablename__ = "chat_message_reads"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    room_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_rooms.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    last_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("room_id", "user_id", name="uq_read_pointer"),)


class ChatReport(TimestampMixin, Base):
    __tablename__ = "chat_reports"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    reporter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False)
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    details: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("reporter_id", "message_id", name="uq_chat_report_once"),
        CheckConstraint("status in ('open','resolved','dismissed')", name="ck_chat_report_status"),
        Index("ix_chat_reports_status_created", "status", "created_at"),
    )


class UserBlock(TimestampMixin, Base):
    __tablename__ = "user_blocks"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    blocker_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    blocked_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    __table_args__ = (
        UniqueConstraint("blocker_id", "blocked_id", name="uq_user_block"),
        CheckConstraint("blocker_id <> blocked_id", name="ck_block_not_self"),
    )


class NotificationPreference(TimestampMixin, Base):
    """Preferências por categoria ({categoria: bool}). Ausência de chave = ativado."""

    __tablename__ = "notification_preferences"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    prefs: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class UserOnboarding(TimestampMixin, Base):
    """Respostas do onboarding. Pendente = required e sem completed_at; conta sem registro não vê o onboarding."""

    __tablename__ = "user_onboarding"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    step: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    answers: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Subscription(TimestampMixin, Base):
    """Assinatura única por usuário (a linha é reaproveitada ao reassinar)."""

    __tablename__ = "subscriptions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), unique=True, nullable=False)
    plan_id: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    provider_subscription_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    provider_status: Mapped[str | None] = mapped_column(String(32))
    checkout_url: Mapped[str | None] = mapped_column(Text)
    monthly_credits: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    canceled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    events: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    billing_cycle: Mapped[str] = mapped_column(String(8), default="monthly", nullable=False)
    # Troca de plano agendada: vale a partir da próxima cobrança (sem cobrança proporcional).
    pending_plan_id: Mapped[str | None] = mapped_column(String(32))
    pending_plan_effective_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # P6: controle da reconciliação (backoff e fila manual). reconcile_state: None = normal, manual = fila manual, done = encerrado
    reconcile_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    next_reconcile_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reconcile_state: Mapped[str | None] = mapped_column(String(16))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        CheckConstraint("status in ('pending','active','past_due','canceled')", name="ck_subscription_status"),
        CheckConstraint("reconcile_state is null or reconcile_state in ('manual','done')", name="ck_subscription_reconcile_state"),
        Index("ix_subscriptions_reconcile", "provider", "status", "next_reconcile_at"),
        CheckConstraint("billing_cycle in ('monthly','annual')", name="ck_subscription_cycle"),
        CheckConstraint("amount_cents > 0 and monthly_credits > 0", name="ck_subscription_positive"),
    )


class SubscriptionChange(TimestampMixin, Base):
    """Upgrade com cobrança proporcional: aplicado uma única vez, somente após o pagamento confirmado."""

    __tablename__ = "subscription_changes"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    subscription_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subscriptions.id", ondelete="RESTRICT"), index=True, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), default="upgrade", nullable=False)
    from_plan_id: Mapped[str] = mapped_column(String(32), nullable=False)
    to_plan_id: Mapped[str] = mapped_column(String(32), nullable=False)
    billing_cycle: Mapped[str] = mapped_column(String(8), nullable=False)
    from_amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    from_monthly_credits: Mapped[int] = mapped_column(Integer, nullable=False)
    to_amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)  # valor das próximas cobranças
    to_monthly_credits: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)  # diferença proporcional cobrada agora
    credits_now: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    monthly_credit_diff: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    schedule: Mapped[list] = mapped_column(JSON, default=list, nullable=False)  # anual: liberações futuras (ISO)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id", ondelete="RESTRICT"), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    provider_synced: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    events: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(100))  # P10/E12: mesma chave = mesma operação
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        CheckConstraint("status in ('pending','applied','canceled','stale','reverted')", name="ck_sub_change_status"),
        UniqueConstraint("subscription_id", "idempotency_key", name="uq_sub_change_idem"),
        # P10: no máximo UM upgrade aguardando pagamento por assinatura (barra requisições simultâneas no banco)
        Index("uq_sub_change_one_pending", "subscription_id", unique=True,
              postgresql_where=text("status = 'pending'"), sqlite_where=text("status = 'pending'")),
        CheckConstraint("kind in ('upgrade')", name="ck_sub_change_kind"),
        CheckConstraint("amount_cents > 0 and credits_now >= 0 and monthly_credit_diff >= 0", name="ck_sub_change_values"),
    )


class AppSetting(Base):
    """Configurações comerciais editáveis no painel (sobrepõem os padrões do ambiente)."""

    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict | list | int] = mapped_column(JSON, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


# ---------- Estúdio YouTube ----------
YT_CHANNEL_STATUSES = ("active", "token_expired", "revoked", "error", "disconnected")
YT_IDEA_STATUSES = ("saved", "in_production", "produced", "archived")
YT_PUBLICATION_STATUSES = ("draft", "in_review", "awaiting_approval", "approved", "scheduled", "preparing", "uploading",
                           "published", "failed", "cancelled")


class YoutubeChannel(TimestampMixin, Base):
    """Canal do YouTube conectado via OAuth. Métricas públicas ficam nulas até a sincronização (nunca estimadas)."""

    __tablename__ = "youtube_channels"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    youtube_channel_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    custom_url: Mapped[str | None] = mapped_column(String(200))
    thumbnail_url: Mapped[str | None] = mapped_column(String(500))
    subscriber_count: Mapped[int | None] = mapped_column(BigInteger)
    hidden_subscriber_count: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    view_count: Mapped[int | None] = mapped_column(BigInteger)
    video_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    default_template_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    analytics_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    analytics_status: Mapped[str | None] = mapped_column(String(20))  # ok, not_authorized, error, token_expired
    analytics_error: Mapped[str | None] = mapped_column(Text)
    revenue_available: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        UniqueConstraint("user_id", "youtube_channel_id", name="uq_yt_channel_user"),
        CheckConstraint(f"status in {YT_CHANNEL_STATUSES}", name="ck_yt_channel_status"),
        Index("ix_yt_channels_user", "user_id"),
    )


class YoutubeChannelCredential(TimestampMixin, Base):
    """Tokens OAuth criptografados. Nunca serializados para a API/frontend."""

    __tablename__ = "youtube_channel_credentials"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("youtube_channels.id", ondelete="CASCADE"), unique=True, nullable=False)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text)
    access_token_enc: Mapped[str | None] = mapped_column(Text)
    access_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scopes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class YoutubeIdea(TimestampMixin, Base):
    __tablename__ = "youtube_ideas"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("youtube_channels.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    topic: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    niche: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="saved", nullable=False)
    is_favorite: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reference: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # snapshot público do vídeo de referência
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        CheckConstraint(f"status in {YT_IDEA_STATUSES}", name="ck_yt_idea_status"),
        Index("ix_yt_ideas_user_created", "user_id", "created_at"),
    )


class YoutubePublication(TimestampMixin, Base):
    """Item da fila de publicação. Só é enviado ao YouTube após confirmação explícita (confirmed_at)."""

    __tablename__ = "youtube_publications"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("video_projects.id", ondelete="SET NULL"))
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("youtube_channels.id", ondelete="SET NULL"))
    video_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    thumbnail_asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    visibility: Mapped[str] = mapped_column(String(16), default="private", nullable=False)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    upload_session_url: Mapped[str | None] = mapped_column(Text)
    bytes_uploaded: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    youtube_video_id: Mapped[str | None] = mapped_column(String(32))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    # categoria, idioma, made_for_kids, conteúdo sintético, notificar inscritos
    options: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}", nullable=False)
    review: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}", nullable=False)
    confirmed_fingerprint: Mapped[str | None] = mapped_column(String(64))
    thumbnail_status: Mapped[str | None] = mapped_column(String(16))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        CheckConstraint(f"status in {YT_PUBLICATION_STATUSES}", name="ck_yt_publication_status"),
        CheckConstraint("visibility in ('private','unlisted','public')", name="ck_yt_publication_visibility"),
        Index("ix_yt_publications_user_status", "user_id", "status"),
        Index("ix_yt_publications_scheduled", "status", "scheduled_at"),
    )


class YoutubeUploadAttempt(TimestampMixin, Base):
    """Histórico imutável de cada ação de publicação (confirmação, envio, retomada, falha, cancelamento) e unidades de cota."""

    __tablename__ = "youtube_upload_attempts"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    publication_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("youtube_publications.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    outcome: Mapped[str] = mapped_column(String(12), default="ok", nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    quota_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    __table_args__ = (
        Index("ix_yt_attempts_publication", "publication_id"),
        Index("ix_yt_attempts_created", "created_at"),
    )



class YoutubeTemplate(TimestampMixin, Base):
    """Molde de produção reutilizável. Configurações validadas no backend (schemas.TemplateSettings)."""

    __tablename__ = "youtube_templates"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    settings: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    script_structure: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    identity: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (Index("ix_yt_templates_user", "user_id", "deleted_at"),)


class YoutubeTemplateChannel(TimestampMixin, Base):
    """Associação N:N: um canal pode ter vários moldes e um molde pode servir a vários canais."""

    __tablename__ = "youtube_template_channels"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    template_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("youtube_templates.id", ondelete="CASCADE"), nullable=False)
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("youtube_channels.id", ondelete="CASCADE"), nullable=False)
    __table_args__ = (
        UniqueConstraint("template_id", "channel_id", name="uq_yt_template_channel"),
        Index("ix_yt_template_channels_channel", "channel_id"),
    )


class YoutubeStyle(TimestampMixin, Base):
    """Estilo de edição personalizado, criado a partir de uma referência analisada por IA."""

    __tablename__ = "youtube_styles"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)  # pending, analyzing, ready, failed
    config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    characteristics: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    reference: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # kind, frame_asset_ids, extracted_palette
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (
        CheckConstraint("status in ('pending','analyzing','ready','failed')", name="ck_yt_style_status"),
        Index("ix_yt_styles_user", "user_id", "deleted_at"),
    )


class YoutubeAnalyticsSnapshot(Base):
    """Métricas diárias do canal vindas da YouTube Analytics API (autorização do proprietário). Nunca estimadas."""

    __tablename__ = "youtube_analytics_snapshots"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("youtube_channels.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    views: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    minutes_watched: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    average_view_duration: Mapped[float | None] = mapped_column(Float)
    subscribers_gained: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    subscribers_lost: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    likes: Mapped[int | None] = mapped_column(Integer)
    estimated_revenue: Mapped[float | None] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        UniqueConstraint("channel_id", "day", name="uq_yt_snapshot_day"),
        Index("ix_yt_snapshots_user_day", "user_id", "day"),
    )


class YoutubeVideoMetric(Base):
    """Desempenho por vídeo em janelas fixas (7d, 28d, 90d, 365d) e catálogo de envios (period='catalog', sem métricas)."""

    __tablename__ = "youtube_video_metrics"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    channel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("youtube_channels.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    youtube_video_id: Mapped[str] = mapped_column(String(32), nullable=False)
    period: Mapped[str] = mapped_column(String(10), nullable=False)
    title: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    thumbnail_url: Mapped[str | None] = mapped_column(String(500))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    views: Mapped[int | None] = mapped_column(BigInteger)
    minutes_watched: Mapped[int | None] = mapped_column(BigInteger)
    average_view_duration: Mapped[float | None] = mapped_column(Float)
    average_view_percentage: Mapped[float | None] = mapped_column(Float)
    likes: Mapped[int | None] = mapped_column(Integer)
    comments: Mapped[int | None] = mapped_column(Integer)
    subscribers_gained: Mapped[int | None] = mapped_column(Integer)
    estimated_revenue: Mapped[float | None] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (
        UniqueConstraint("channel_id", "youtube_video_id", "period", name="uq_yt_video_metric"),
        Index("ix_yt_video_metrics_channel_period", "channel_id", "period"),
    )


YT_BATCH_STATUSES = ("draft", "running", "paused", "completed", "cancelled")
YT_BATCH_ITEM_STATUSES = ("pending", "running", "completed", "failed", "cancelled", "insufficient_balance")


class YoutubeBatchJob(TimestampMixin, Base):
    """Lote de produções automáticas. Cada item vira uma produção independente (projeto + job próprio)."""

    __tablename__ = "youtube_batch_jobs"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    channel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("youtube_channels.id", ondelete="SET NULL"))
    config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # molde, estilo, duração, idioma, voz, formato
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    strategy: Mapped[str] = mapped_column(String(10), default="all", nullable=False)  # all | partial
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        CheckConstraint(f"status in {YT_BATCH_STATUSES}", name="ck_yt_batch_status"),
        Index("ix_yt_batches_user", "user_id", "created_at"),
    )


class YoutubeBatchItem(TimestampMixin, Base):
    __tablename__ = "youtube_batch_items"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uid)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("youtube_batch_jobs.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    theme: Mapped[str] = mapped_column(String(500), nullable=False)
    idea_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("youtube_ideas.id", ondelete="SET NULL"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("video_projects.id", ondelete="SET NULL"))
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        CheckConstraint(f"status in {YT_BATCH_ITEM_STATUSES}", name="ck_yt_batch_item_status"),
        Index("ix_yt_batch_items_batch", "batch_id", "position"),
    )
