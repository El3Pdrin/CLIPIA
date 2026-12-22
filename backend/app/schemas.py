"""Schemas Pydantic (contrato da API)."""
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator


def password_strength(v: str) -> str:
    if not any(c.isdigit() for c in v) or not any(c.isalpha() for c in v):
        raise ValueError("A senha deve conter letras e números")
    if len(v.encode()) > 72:  # o bcrypt ignora o que passa de 72 bytes
        raise ValueError("A senha pode ter no máximo 72 bytes (cerca de 72 caracteres sem acentos)")
    return v


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth ----------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=2, max_length=120)
    accept_terms: bool

    @field_validator("accept_terms")
    @classmethod
    def must_accept(cls, v: bool) -> bool:
        if not v:
            raise ValueError("É necessário aceitar os termos de uso")
        return v

    @field_validator("password")
    @classmethod
    def strong(cls, v: str) -> str:
        return password_strength(v)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=8, max_length=128)

    check_strong = field_validator("new_password")(lambda cls, v: password_strength(v))


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)

    check_strong = field_validator("new_password")(lambda cls, v: password_strength(v))


class ProfileOut(ORM):
    name: str
    avatar_url: str | None
    locale: str
    username: str | None = None
    bio: str | None = None
    is_public: bool = True


class ProfileUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=500)
    locale: str | None = Field(default=None, max_length=10)
    username: str | None = Field(default=None, min_length=3, max_length=30)
    bio: str | None = Field(default=None, max_length=300)
    is_public: bool | None = None

    @field_validator("avatar_url")
    @classmethod
    def _avatar_https(cls, v: str | None) -> str | None:
        if v and (not v.lower().startswith("https://") or any(c.isspace() for c in v) or len(v) < 12):
            raise ValueError("O avatar deve ser um endereço https://")
        return v


class UserOut(ORM):
    id: uuid.UUID
    email: str
    role: str
    is_blocked: bool
    created_at: datetime
    profile: ProfileOut


class MeOut(UserOut):
    balance: int
    reserved: int
    unread_notifications: int
    welcome_pending: int = 0  # créditos de boas-vindas aguardando confirmação do e-mail
    onboarding_pending: bool = False


# ---------- Onboarding ----------
ONBOARDING_STEPS = 7
Goal = Literal["videos", "cortes", "youtube", "personagens", "empresa", "explorar"]
InterestTool = Literal["clips", "stories", "youtube", "characters", "community", "batch", "calendar", "library"]


class OnboardingAnswers(BaseModel):
    usage: Literal["pessoal", "empresa"] | None = None
    goals: list[Goal] = Field(default_factory=list, max_length=20)
    tools: list[InterestTool] = Field(default_factory=list, max_length=20)
    source: Literal["instagram", "tiktok", "youtube", "google", "amigos", "influenciadores", "comunidades", "anuncios", "outro"] | None = None
    source_other: str | None = Field(default=None, max_length=80)
    difficulty: Literal["custos", "comecar", "qualidade", "edicao", "consistencia", "ferramentas"] | None = None

    @field_validator("goals", "tools")
    @classmethod
    def _unique(cls, v: list) -> list:
        return list(dict.fromkeys(v))

    @field_validator("source_other")
    @classmethod
    def _clean(cls, v: str | None) -> str | None:
        return " ".join(v.split()) or None if v else None


class OnboardingSaveIn(BaseModel):
    step: int | None = Field(default=None, ge=1, le=ONBOARDING_STEPS)
    answers: OnboardingAnswers | None = None


class OnboardingCompleteIn(BaseModel):
    accept_terms: bool = False


class PromoCodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=60)


class OnboardingOut(BaseModel):
    pending: bool
    step: int
    answers: OnboardingAnswers
    completed_at: datetime | None
    terms_accepted_at: datetime | None


class VerifyEmailIn(BaseModel):
    token: str = Field(min_length=10, max_length=1000)


class AuthOut(BaseModel):
    """O token vai só no cookie httpOnly: não é devolvido no corpo (um XSS não conseguiria lê-lo)."""
    user: MeOut


# ---------- Créditos ----------
class WalletOut(BaseModel):
    balance: int
    reserved: int
    # Saldo disponível por origem (assinatura, adicionais, boas-vindas, outros) e próxima expiração
    breakdown: dict | None = None
    next_grant: dict | None = None
    # Consumo do ciclo atual do plano e nível de alerta (None sem assinatura com créditos mensais)
    usage: dict | None = None


class TransactionOut(ORM):
    id: uuid.UUID
    type: str
    amount: int
    balance_after: int
    description: str
    job_id: uuid.UUID | None
    payment_id: uuid.UUID | None
    is_test: bool
    created_at: datetime
    tool: str | None = None  # clipes | video_3d | youtube (consumo identificado pela ferramenta)


class PackageOut(BaseModel):
    id: str
    name: str
    credits: int
    price_cents: int
    price_label: str
    price_per_credit_cents: float
    active: bool = True


class PricingOut(BaseModel):
    base_pack: dict
    story: dict[str, int]
    edits: dict[str, int]
    clips: dict[str, int]
    youtube: dict[str, int] = {}
    subtitles: dict[str, int] = {}
    free_script_generations_per_project: int


class QuoteOut(BaseModel):
    credits: int
    breakdown: list[dict] = []
    balance: int
    sufficient: bool


class Page(BaseModel):
    items: list[Any]
    total: int


# ---------- Pagamentos ----------
class PlanOut(BaseModel):
    id: str
    name: str
    monthly_credits: int
    price_cents: int
    price_label: str
    price_per_credit_cents: float
    features: list[str]
    pending: list[str] = []
    recommended: bool = False
    active: bool = True
    annual_price_cents: int | None = None
    annual_price_label: str | None = None
    annual_monthly_equivalent_cents: int | None = None
    annual_monthly_equivalent_label: str | None = None
    annual_savings_cents: int | None = None
    annual_discount_percent: float | None = None
    tools: list[str] = []
    legacy: bool = False


class SubscribeIn(BaseModel):
    plan_id: str = Field(min_length=1, max_length=32)
    billing_cycle: Literal["monthly", "annual"] = "monthly"
    method: Literal["pix", "card", "boleto"] = "card"
    cpf_cnpj: str | None = Field(default=None, max_length=20)


class ChangePlanIn(BaseModel):
    plan_id: str = Field(min_length=1, max_length=32)


class UpgradeIn(BaseModel):
    plan_id: str = Field(min_length=1, max_length=32)
    method: Literal["pix", "card", "boleto"] = "pix"
    cpf_cnpj: str | None = Field(default=None, max_length=20)


class FactoryStepIn(BaseModel):
    key: str = Field(max_length=32)
    quantity: int = Field(default=0, ge=0, le=100)
    minutes: float = Field(default=0, ge=0, le=180)
    duration_seconds: int = Field(default=60, ge=10, le=600)
    source_seconds: float = Field(default=60, ge=1, le=6 * 3600)
    max_seconds: int = Field(default=60, ge=5, le=180)
    captions: bool = True
    reuse: bool = False


class FactoryQuoteIn(BaseModel):
    steps: list[FactoryStepIn] = Field(min_length=1, max_length=12)


class CheckoutIn(BaseModel):
    package_id: str
    method: Literal["pix", "card", "boleto"]
    # Somente no primeiro pagamento pelo Asaas: enviado ao gateway e não armazenado no CLIPIA.
    cpf_cnpj: str | None = Field(default=None, max_length=20)


class PaymentOut(ORM):
    id: uuid.UUID
    provider: str
    method: str
    package_id: str
    credits: int
    amount_cents: int
    currency: str
    status: str
    provider_status: str | None
    checkout_url: str | None
    pix_qr_code: str | None
    pix_qr_code_base64: str | None
    bank_slip_url: str | None = None
    is_test: bool
    created_at: datetime
    approved_at: datetime | None


# ---------- Projetos ----------
class ProjectCreateIn(BaseModel):
    type: Literal["clips", "stories"]
    title: str = Field(min_length=1, max_length=200)


class ProjectUpdateIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class AssetOut(ORM):
    id: uuid.UUID
    kind: str
    content_type: str
    size_bytes: int
    duration_seconds: float | None
    width: int | None
    height: int | None
    is_mock: bool
    scene_id: uuid.UUID | None
    meta: dict
    created_at: datetime


class SceneOut(ORM):
    id: uuid.UUID
    kind: str
    index: int
    title: str | None
    narration: str | None
    visual_prompt: str | None
    caption: str | None
    start_seconds: float | None
    end_seconds: float | None
    duration_seconds: float | None
    score: float | None
    reframe_x: float
    character_ids: list
    image_asset_id: uuid.UUID | None
    audio_asset_id: uuid.UUID | None
    output_asset_id: uuid.UUID | None
    status: str
    dirty: list


class JobOut(ORM):
    id: uuid.UUID
    project_id: uuid.UUID | None
    type: str
    status: str
    stage: str
    progress: int
    cost_credits: int
    error_code: str | None
    error_message: str | None
    failure_kind: str | None
    refund_status: str
    is_mock: bool
    output_asset_id: uuid.UUID | None
    result: dict
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ProjectOut(ORM):
    id: uuid.UUID
    type: str
    title: str
    status: str
    settings: dict
    script: dict | None
    script_generations: int
    created_at: datetime
    updated_at: datetime


class ProjectDetailOut(ProjectOut):
    scenes: list[SceneOut]
    assets: list[AssetOut]
    jobs: list[JobOut]


# ---------- Clips ----------
class ImportCheckIn(BaseModel):
    url: str = Field(min_length=5, max_length=500)
    platform: Literal["youtube", "twitch"]


class ImportIn(ImportCheckIn):
    rights_confirmed: bool

    @field_validator("rights_confirmed")
    @classmethod
    def _must_confirm(cls, v: bool) -> bool:
        if not v:
            raise ValueError("Confirme que você tem os direitos ou a autorização para usar este vídeo")
        return v


class ImportCheckOut(BaseModel):
    platform: str
    video_id: str
    url: str
    title: str | None
    author: str | None
    thumbnail_url: str | None
    duration_seconds: float | None
    verified: bool
    available: bool


class ClipsProcessIn(BaseModel):
    clip_count: int = Field(default=5, ge=1, le=20)
    aspect: Literal["9:16", "1:1", "16:9"] = "9:16"
    captions: bool = True
    caption_style: Literal["bold", "minimal", "karaoke"] = "bold"
    min_seconds: int = Field(default=15, ge=5, le=120)
    max_seconds: int = Field(default=60, ge=10, le=180)
    language: str = Field(default="pt-BR", max_length=10)


class ClipUpdateIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    caption: str | None = Field(default=None, max_length=5000)
    start_seconds: float | None = Field(default=None, ge=0)
    end_seconds: float | None = Field(default=None, ge=0)
    reframe_x: float | None = Field(default=None, ge=0, le=1)


class EditQuoteOut(BaseModel):
    credits: int
    reprocess: list[str]
    reason: str


# ---------- Stories ----------
class StoryScriptIn(BaseModel):
    prompt: str = Field(min_length=10, max_length=4000)
    duration_seconds: Literal[30, 60, 120, 300] = 60
    style: str = Field(default="cinematográfico", max_length=60)
    aspect: Literal["9:16", "1:1", "16:9"] = "9:16"
    language: str = Field(default="pt-BR", max_length=10)
    voice: str | None = Field(default=None, max_length=60)
    character_ids: list[uuid.UUID] = Field(default_factory=list, max_length=6)


class StoryScene(BaseModel):
    """Cena do roteiro. Usado para validar o JSON retornado pelo LLM."""

    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=0, le=99)
    title: str = Field(min_length=1, max_length=120)
    narration: str = Field(min_length=1, max_length=1200)
    visual_prompt: str = Field(min_length=1, max_length=1500)
    duration_seconds: float = Field(ge=2, le=60)
    character_names: list[str] = Field(default_factory=list, max_length=6)
    animate: bool = False  # "Animar com IA": cobrado por segundo animado; sem isso, zoom suave na imagem


class StoryScript(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=160)
    logline: str = Field(min_length=1, max_length=500)
    scenes: list[StoryScene] = Field(min_length=1, max_length=40)


class StoryScriptUpdateIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    logline: str = Field(default="", max_length=500)
    scenes: list[StoryScene] = Field(min_length=1, max_length=40)


class StoryEditIn(BaseModel):
    edit_type: Literal["text", "caption", "music", "scene_image", "full"]
    scene_id: uuid.UUID | None = None
    payload: dict = Field(default_factory=dict)
    dry_run: bool = False


# ---------- Personagens ----------
class CharacterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=2000)
    visual_traits: str = Field(default="", max_length=2000)
    voice: str | None = Field(default=None, max_length=60)


class CharacterOut(ORM):
    id: uuid.UUID
    name: str
    description: str
    visual_traits: str
    voice: str | None
    created_at: datetime
    reference_url: str | None = None


# ---------- Notificações ----------
class NotificationOut(ORM):
    id: uuid.UUID
    kind: str
    title: str
    body: str
    link: str | None
    read_at: datetime | None
    created_at: datetime

    @computed_field
    @property
    def category(self) -> str:
        from app.services.notifications import category_of

        return category_of(self.kind)


class NotificationPrefsIn(BaseModel):
    prefs: dict[str, bool]


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    body: str = Field(default="", max_length=1000)
    link: str | None = Field(default=None, max_length=300)

    @field_validator("link")
    @classmethod
    def _internal_link(cls, v):
        if v and not (v.startswith("/") and not v.startswith("//")):
            raise ValueError("Use um link interno (ex.: /app/creditos)")
        return v or None


# ---------- Admin ----------
class AdminReasonIn(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)


class ModerationResolveIn(BaseModel):
    target_type: Literal["post", "comment", "message"]
    target_id: uuid.UUID
    action: Literal["remove", "dismiss"]
    reason: str = Field(min_length=5, max_length=500)
    block_author: bool = False


class PackageConfigIn(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,31}$")
    name: str = Field(min_length=2, max_length=40)
    credits: int = Field(ge=1, le=1_000_000)
    price_cents: int = Field(ge=100, le=10_000_000)
    active: bool = True


class ModelCostIn(BaseModel):
    """Custo real (centavos) informado pelo administrador para um provedor/modelo. Nunca exposto a usuários."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{1,47}$")
    provider: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=60)
    label: str = Field(default="", max_length=60)
    image_cents: float = Field(default=0, ge=0, le=100_000)
    animation_second_cents: float = Field(default=0, ge=0, le=100_000)
    tts_minute_cents: float = Field(default=0, ge=0, le=100_000)
    render_minute_cents: float = Field(default=0, ge=0, le=100_000)
    fixed_cents: float = Field(default=0, ge=0, le=1_000_000)
    # LLM: preço por milhão de tokens (centavos), conforme a tabela vigente do fornecedor
    input_mtok_cents: float = Field(default=0, ge=0, le=1_000_000)
    output_mtok_cents: float = Field(default=0, ge=0, le=1_000_000)
    retry_factor: float = Field(default=1.0, ge=1.0, le=3.0)
    active: bool = True


class PlanConfigIn(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,31}$")
    name: str = Field(min_length=2, max_length=40)
    monthly_credits: int = Field(ge=1, le=1_000_000)
    price_cents: int = Field(ge=100, le=10_000_000)
    annual_price_cents: int | None = Field(default=None, ge=100, le=100_000_000)
    active: bool = True
    recommended: bool = False
    features: list[str] = Field(default_factory=list, max_length=12)
    pending: list[str] = Field(default_factory=list, max_length=12)
    # Ferramentas liberadas pelo plano; legacy = plano antigo com acesso total.
    tools: list[Literal["clips", "stories", "youtube_basic", "youtube_pro", "batch", "characters", "factory"]] = \
        Field(default_factory=list, max_length=7)
    legacy: bool = False

    @field_validator("pending")
    @classmethod
    def _pending(cls, v):
        return [f.strip()[:80] for f in v if f.strip()]

    @field_validator("features")
    @classmethod
    def _features(cls, v):
        v = [f.strip()[:80] for f in v if f.strip()]
        return v


class PricingUpdateIn(BaseModel):
    """Valores None voltam ao padrão do ambiente."""

    values: dict[str, int | None] = Field(default_factory=dict)
    packages: list[PackageConfigIn] | None = Field(default=None, min_length=1, max_length=12)
    plans: list[PlanConfigIn] | None = Field(default=None, min_length=1, max_length=8)
    reset_packages: bool = False
    reset_plans: bool = False
    model_costs: list[ModelCostIn] | None = Field(default=None, max_length=30)
    story_cost_model: str | None = Field(default=None, max_length=48)  # "" desativa o custo variável
    reason: str = Field(min_length=5, max_length=500)

    @field_validator("packages", "plans")
    @classmethod
    def _unique_ids(cls, v):
        if v is not None and len({i.id for i in v}) != len(v):
            raise ValueError("IDs repetidos")
        return v


class AdminCreditAdjustIn(BaseModel):
    amount: int = Field(ge=-100000, le=100000)
    reason: str = Field(min_length=10, max_length=1000)

    @field_validator("amount")
    @classmethod
    def nonzero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("O valor não pode ser zero")
        return v


class AdminProviderUpdateIn(BaseModel):
    enabled: bool | None = None
    options: dict | None = None
    cost_per_unit_cents: int | None = Field(default=None, ge=0)


class AuditOut(ORM):
    id: uuid.UUID
    actor_id: uuid.UUID | None
    action: str
    target_type: str
    target_id: str | None
    reason: str | None
    data: dict
    ip: str | None
    created_at: datetime


# ---------- Comunidade ----------
class PostPublishIn(BaseModel):
    project_id: uuid.UUID
    asset_id: uuid.UUID
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=2000)
    category: str | None = Field(default=None, max_length=40)
    thumbnail_asset_id: uuid.UUID | None = None
    visibility: Literal["public", "unlisted", "private"] = "public"


class PostUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    category: str | None = Field(default=None, max_length=40)
    visibility: Literal["public", "unlisted", "private"] | None = None


class AuthorOut(BaseModel):
    id: uuid.UUID
    name: str
    username: str | None
    avatar_url: str | None


class CategoryOut(ORM):
    slug: str
    name: str


class PostOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID | None = None  # só para o dono
    asset_id: uuid.UUID | None = None  # só para o dono
    title: str
    description: str
    kind: str
    visibility: str
    status: str
    category: CategoryOut | None
    author: AuthorOut
    created_at: datetime
    view_count: int
    like_count: int
    comment_count: int
    share_count: int
    liked_by_me: bool
    is_owner: bool
    video_url: str | None
    thumbnail_url: str | None
    duration_seconds: float | None
    is_mock: bool


class ViewIn(BaseModel):
    watched_seconds: float = Field(ge=0, le=86400)


class ShareIn(BaseModel):
    channel: Literal["link", "whatsapp", "x", "facebook", "telegram", "native", "other"] = "link"


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    parent_id: uuid.UUID | None = None


class CommentOut(BaseModel):
    id: uuid.UUID
    post_id: uuid.UUID
    parent_id: uuid.UUID | None
    body: str
    author: AuthorOut
    created_at: datetime
    like_count: int
    reply_count: int
    liked_by_me: bool
    is_owner: bool
    deleted: bool


class ReportIn(BaseModel):
    target_type: Literal["post", "comment"]
    target_id: uuid.UUID
    reason: Literal["spam", "ofensivo", "violencia", "sexual", "direitos_autorais", "enganoso", "outro"]
    details: str | None = Field(default=None, max_length=1000)


class PublicProfileOut(BaseModel):
    id: uuid.UUID
    name: str
    username: str
    avatar_url: str | None
    bio: str | None
    joined_at: datetime
    is_public: bool
    is_me: bool
    is_following: bool
    followers: int
    following: int
    views_received: int
    likes_received: int
    posts: int
