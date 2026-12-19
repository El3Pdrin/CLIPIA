"""Configuração central. Todos os segredos vêm exclusivamente de variáveis de ambiente."""
import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # .env do backend + .env.local da raiz do projeto (o último tem prioridade). Variáveis do sistema prevalecem sobre ambos.
    model_config = SettingsConfigDict(env_file=(".env", "../.env.local"), env_file_encoding="utf-8", extra="ignore")

    # Marca (provisória e configurável)
    BRAND_NAME: str = "CLIPIA"

    ENV: Literal["development", "test", "production"] = "development"
    SECRET_KEY: str = "dev-only-change-me-please-32-characters-min"
    ACCESS_TOKEN_MINUTES: int = 60 * 24
    COOKIE_SECURE: bool = False
    COOKIE_DOMAIN: str | None = None

    DATABASE_URL: str = "postgresql+psycopg://app:app@localhost:5432/app"
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_TASK_ALWAYS_EAGER: bool = False

    API_PUBLIC_URL: str = "http://localhost:8000"
    FRONTEND_URL: str = "http://localhost:3000"
    CORS_ORIGINS: str = "http://localhost:3000"

    # Proxies reversos confiáveis à frente da API (0 = ignora X-Forwarded-For; 1 = um proxy, ex.: Nginx/Traefik).
    TRUSTED_PROXY_HOPS: int = 0
    DOCS_ENABLED: bool | None = None  # padrão: desativado em produção
    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = False

    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_PER_MINUTE: int = 120
    RATE_LIMIT_AUTH_PER_MINUTE: int = 10
    # Tentativas de login por conta (qualquer IP) na janela; protege contra força bruta distribuída
    LOGIN_ACCOUNT_MAX_ATTEMPTS: int = 10
    LOGIN_ACCOUNT_WINDOW_SECONDS: int = 900

    # Provedores de IA
    AI_PROVIDER_MODE: Literal["mock", "live"] = "mock"
    LLM_PROVIDER: str | None = None  # mock | anthropic
    IMAGE_PROVIDER: str | None = None  # gemini | mock | none
    GEMINI_API_KEY: str | None = None  # chave exclusiva do Gemini API (plano pago: dados não usados para treino)
    GEMINI_IMAGE_MODEL: str = "gemini-nano-banana-2.1"
    GEMINI_IMAGE_SIZE: str = "1K"  # 1K = 1120 tokens de saída por imagem (US$0,0336); 2K reduz a margem
    GEMINI_API_REVISION: str = "2026-05-20"  # revisão fixa da Interactions API usada na documentação oficial
    GEMINI_IMAGE_TIMEOUT_SECONDS: int = 300  # a documentação recomenda 300 s ou mais
    GEMINI_USD_PER_MILLION_INPUT: float = 1.50  # texto/imagem de entrada (ai.google.dev pricing, 12/2026)
    GEMINI_USD_PER_MILLION_OUTPUT_TEXT: float = 7.50  # texto e raciocínio
    GEMINI_USD_PER_MILLION_OUTPUT_IMAGE: float = 30.0  # imagem de saída
    ANIMATION_PROVIDER: str | None = None  # runway | mock | none
    RUNWAY_API_KEY: str | None = None  # chave do portal de desenvolvedor da Runway (dev.runwayml.com)
    RUNWAY_API_VERSION: str = "2024-11-06"  # cabeçalho X-Runway-Version
    RUNWAY_VIDEO_MODEL: str = "gen4_turbo"  # 5 créditos Runway por segundo, 2 a 10 s
    RUNWAY_CREDITS_PER_SECOND: float = 5  # só quando a tarefa não informa o custo
    RUNWAY_USD_PER_CREDIT: float = 0.01
    RUNWAY_TASK_TIMEOUT_SECONDS: int = 900  # espera máxima por segmento; tarefa em execução fica para ser retomada
    ANIMATION_POLICY_REFUSALS_PER_DAY: int = 3  # recusas por conteúdo em 24 h que bloqueiam novas animações (0 = sem limite)
    TTS_PROVIDER: str | None = None  # polly | mock | none
    POLLY_ACCESS_KEY_ID: str | None = None  # usuário IAM exclusivo (somente polly:SynthesizeSpeech), separado do R2
    POLLY_SECRET_ACCESS_KEY: str | None = None
    POLLY_REGION: str = "us-east-1"  # motor Neural indisponível em sa-east-1
    POLLY_USD_PER_MILLION_CHARS: float = 16.0  # tarifa do motor Neural (aws.amazon.com/polly/pricing, 12/2026)
    TRANSCRIPTION_PROVIDER: str | None = None  # deepgram | mock | none
    DEEPGRAM_API_KEY: str | None = None
    DEEPGRAM_MODEL: str = "nova-3"
    DEEPGRAM_USD_PER_MINUTE: float = 0.0043  # tarifa pay-as-you-go do Nova-3 monolíngue (deepgram.com/pricing, 12/2026)
    DEEPGRAM_TIMEOUT_SECONDS: int = 900  # o Deepgram encerra processamentos acima de 10 min (HTTP 504)
    USD_BRL_RATE: float = 0.0  # câmbio para registrar em reais o custo de provedores cobrados em dólar
    ANTHROPIC_API_KEY: str | None = None
    ANTHROPIC_MODEL: str = "claude-opus-5-5"
    ANTHROPIC_EFFORT: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    FREE_SCRIPT_GENERATIONS_PER_PROJECT: int = 5

    # Importação de vídeo por link (YouTube / clipes da Twitch)
    MEDIA_IMPORT_PROVIDER: str | None = None  # ytdlp | mock | none (padrão: mock no modo mock, senão none)
    TWITCH_CLIENT_ID: str | None = None  # opcional: valida clipes pela API oficial (Helix) antes de importar
    TWITCH_CLIENT_SECRET: str | None = None
    # Estúdio YouTube — OAuth do Google (nunca versionar valores reais)
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None
    GOOGLE_OAUTH_REDIRECT_URI: str | None = None  # padrão: {API_PUBLIC_URL}/api/v1/youtube/oauth/callback
    TOKEN_ENCRYPTION_KEY: str | None = None  # chave Fernet para criptografar tokens OAuth
    # Caçador de Ideias: dados públicos via YouTube Data API (chave de API restrita à YouTube Data API v3)
    YOUTUBE_API_KEY: str | None = None
    YOUTUBE_DAILY_QUOTA: int = 9000  # unidades/dia reservadas para pesquisas (cota padrão do Google: 10.000)
    YOUTUBE_SEARCHES_PER_USER_DAY: int = 40
    YOUTUBE_SEARCH_CACHE_SECONDS: int = 21600
    # Publicação: orçamento diário de unidades da YouTube Data API para envios (videos.insert + thumbnails.set).
    # Conferir os custos vigentes na documentação do Google e a cota liberada para o projeto.
    YOUTUBE_UPLOAD_DAILY_QUOTA: int = 10000
    YOUTUBE_UPLOAD_QUOTA_COST: int = 1600
    YOUTUBE_THUMBNAIL_QUOTA_COST: int = 50

    # Storage
    STORAGE_PROVIDER: Literal["local", "r2"] = "local"
    STORAGE_LOCAL_DIR: str = "./storage"
    # true somente quando API e workers montam o MESMO volume persistente em STORAGE_LOCAL_DIR (ex.: docker compose
    # em um único servidor). Em hospedagem gerenciada (Render/Railway) cada serviço tem disco próprio e efêmero: use R2.
    STORAGE_LOCAL_SHARED: bool = False
    # Arquivos de projetos excluídos pelo usuário são apagados do armazenamento após este prazo
    PROJECT_FILE_RETENTION_DAYS: int = 7
    SIGNED_URL_TTL_SECONDS: int = 3600
    R2_ACCOUNT_ID: str | None = None
    R2_ACCESS_KEY_ID: str | None = None
    R2_SECRET_ACCESS_KEY: str | None = None
    R2_BUCKET: str | None = None

    # Mídia
    FFMPEG_BIN: str = "ffmpeg"
    FFPROBE_BIN: str = "ffprobe"
    FFMPEG_DISABLED: bool = False
    MAX_UPLOAD_MB: int = 2048
    MAX_UPLOAD_MINUTES: int = 180
    WORK_DIR: str = "./work"

    # Pagamentos
    PAYMENT_PROVIDER: Literal["mock", "mercadopago", "asaas"] = "mock"
    MERCADOPAGO_ACCESS_TOKEN: str | None = None
    # Asaas (ambiente preparado; ainda sem serviço de cobrança ativo). Somente servidor: nunca expor ao frontend.
    ASAAS_API_KEY: SecretStr | None = None
    ASAAS_API_URL: str = "https://api-sandbox.asaas.com/v3"
    ASAAS_ENV: Literal["sandbox", "production"] = "sandbox"
    # Token dos webhooks (32–255 caracteres), configurado no painel do Asaas. Diferente da chave da API.
    ASAAS_WEBHOOK_TOKEN: SecretStr | None = None
    # Obrigatório para contas Asaas criadas a partir de 13/06/2024 (identifica a aplicação).
    ASAAS_USER_AGENT: str = "CLIPIA/1.0"
    # Trava de segurança: pagamentos reais (ASAAS_ENV=production) só com liberação explícita.
    ASAAS_ALLOW_PRODUCTION: bool = False
    # D4: estorno automático SÓ de valor pago em duplicidade comprovada (upgrade que não pôde ser aplicado, assinatura
    # órfã paga com a assinatura registrada já paga). Boleto ou falha no estorno → fila manual. false = sempre manual.
    ASAAS_AUTO_REFUND: bool = True
    MERCADOPAGO_WEBHOOK_SECRET: str | None = None
    MERCADOPAGO_API_BASE: str = "https://api.mercadopago.com"

    # Créditos (preço e consumo provisórios, configuráveis)
    CREDIT_BASE_PACK_CREDITS: int = 30
    CREDIT_BASE_PACK_PRICE_CENTS: int = 500
    PRICE_STORY_30S: int = 18
    PRICE_STORY_60S: int = 30
    PRICE_STORY_120S: int = 55
    PRICE_STORY_300S: int = 125
    PRICE_SCENE_CHANGE: int = 5
    PRICE_TEXT_EDIT: int = 0
    PRICE_CAPTION_EDIT: int = 0
    PRICE_MUSIC_EDIT: int = 0
    PRICE_CLIPS_PER_SOURCE_MINUTE: int = 2  # análise do vídeo-fonte
    PRICE_CLIPS_MINIMUM: int = 0
    PRICE_CLIPS_PER_CUT: int = 2
    PRICE_CLIPS_CAPTIONS_PER_MINUTE: int = 1  # por minuto de corte legendado
    PRICE_CLIPS_CUSTOM_CAPTIONS: int = 2  # adicional por corte (recurso ainda não disponível na interface)
    PRICE_CLIPS_RESIZE_PER_CUT: int = 1  # quando o formato final difere do vídeo-fonte
    PRICE_SUBTITLES_PER_MINUTE: int = 1
    PRICE_SUBTITLE_TRANSLATION_PER_MINUTE: int = 1  # recurso ainda não disponível
    # E-mail transacional (SMTP; 465 = SSL, demais portas = STARTTLS)
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SMTP_FROM: str | None = None

    # Créditos de boas-vindas (uma vez por e-mail, após a confirmação) e validade dos créditos (0 = não expiram)
    WELCOME_CREDITS: int = 30
    WELCOME_CREDITS_VALID_DAYS: int = 0
    ADDON_CREDITS_VALID_DAYS: int = 0
    SUBSCRIPTION_CREDITS_EXPIRE_DAYS_AFTER_END: int = 0  # após o fim da assinatura; 0 = continuam válidos
    ADDON_REQUIRES_SUBSCRIPTION: int = 1  # 1 = pacotes adicionais só para assinantes ativos
    # Permissões por plano: 0 = desligado (todas as ferramentas liberadas, comportamento anterior).
    PLAN_ACCESS_ENFORCED: int = 0
    SUBSCRIPTION_GRACE_DAYS: int = 3  # dias corridos após o vencimento com acesso normal
    UPGRADE_MIN_CHARGE_CENTS: int = 500  # valor mínimo da cobrança proporcional do upgrade (confirmar no Sandbox)
    FREE_PLAN_TOOLS: str = "clips,youtube_basic"  # ferramentas de quem não tem plano
    TARGET_MARGIN_PERCENT: int = 60  # meta de margem bruta sobre o custo direto (não é garantia)
    REVENUE_PER_CREDIT_OVERRIDE_MILLICENTS: int = 0  # 0 = automático (menor receita efetiva por crédito)
    PRICE_CLIP_RERENDER_TRIM: int = 1
    # Estúdio YouTube (créditos)
    PRICE_YT_SCRIPT: int = 10
    PRICE_YT_SCRIPT_TOOL: int = 2
    PRICE_YT_IDEA_ANALYSIS: int = 5
    PRICE_YT_STYLE_ANALYSIS: int = 8
    PRICE_YT_VOICE_PER_MINUTE: int = 2
    PRICE_YT_IMAGE_SCENE: int = 4
    PRICE_YT_VIDEO_SCENE: int = 30  # substituído por imagem + PRICE_ANIMATION_PER_SECOND (B4); mantido por compatibilidade
    PRICE_ANIMATION_PER_SECOND: int = 6  # animação com IA (Gen-4 Turbo): por segundo animado, Vídeo 3D e Estúdio YouTube
    PRICE_YT_RENDER_PER_MINUTE: int = 5
    PRICE_YT_THUMBNAIL: int = 4
    PRICE_YT_METADATA: int = 3

    # Comunidade (regras configuráveis)
    COMMUNITY_VIEW_MIN_SECONDS: float = 3.0  # tempo mínimo assistido para contar visualização
    COMMUNITY_VIEW_MIN_RATIO: float = 0.3  # ou esta fração da duração, o que for menor
    COMMUNITY_VIEW_WINDOW_HOURS: int = 24  # 1 visualização por usuário/post por janela
    COMMUNITY_SHARE_WINDOW_HOURS: int = 24  # 1 compartilhamento contabilizado por usuário/post por janela
    COMMUNITY_COMMENTS_PER_MINUTE: int = 10
    COMMUNITY_ACTIONS_PER_MINUTE: int = 60
    COMMUNITY_FOR_YOU_DAYS: int = 14
    COMMUNITY_FOR_YOU_CANDIDATES: int = 500
    COMMUNITY_FOLLOW_BOOST: float = 1.5

    # Bate-papo
    CHAT_MESSAGES_PER_MINUTE: int = 20
    CHAT_MAX_MESSAGE_CHARS: int = 4000
    CHAT_MAX_LINKS_PER_MESSAGE: int = 5
    CHAT_DUPLICATE_WINDOW_SECONDS: int = 30  # mesma mensagem repetida neste intervalo é bloqueada
    CHAT_UPLOADS_PER_MINUTE: int = 10
    CHAT_MAX_IMAGE_MB: int = 10
    CHAT_MAX_VIDEO_MB: int = 50
    CHAT_MAX_ATTACHMENTS: int = 4
    CHAT_LINK_PREVIEW_ENABLED: bool = True
    CHAT_PRESENCE_TTL_SECONDS: int = 60  # sem heartbeat neste intervalo = offline
    CHAT_HISTORY_PAGE: int = 50
    # Pacotes adicionais (créditos avulsos)
    PACKAGES_JSON: str = Field(
        default='[{"id":"pequeno","name":"Pequeno","credits":100,"price_cents":2490,"active":true},'
        '{"id":"medio","name":"Médio","credits":250,"price_cents":5490,"active":true},'
        '{"id":"grande","name":"Grande","credits":600,"price_cents":11990,"active":true},'
        '{"id":"premium","name":"Premium","credits":1500,"price_cents":24990,"active":true}]'
    )
    # Planos: créditos mensais acumulam enquanto a assinatura estiver ativa. "pending" = benefício ainda não disponível.
    PLANS_JSON: str = Field(
        default='[{"id":"creator","name":"Creator","monthly_credits":120,"price_cents":2990,"annual_price_cents":30498,"active":true,'
        '"features":["120 créditos por mês (acumulam)","AI Clips","AI Video 3D","Roteiros, títulos e descrições com IA",'
        '"Thumbnails com IA","Estúdio YouTube","Meus Projetos, Biblioteca e Comunidade"],"pending":["Limites de uso do AI Video 3D por plano"]},'
        '{"id":"pro","name":"Pro","monthly_credits":300,"price_cents":5990,"annual_price_cents":61098,"active":true,"recommended":true,'
        '"features":["300 créditos por mês (acumulam)","Tudo do Creator","Personagens personalizados","Produções em Lote do Estúdio YouTube"],'
        '"pending":["AI Video Factory","Mais gerações simultâneas","Exportações sem marca d’água","Templates avançados"]},'
        '{"id":"studio","name":"Studio","monthly_credits":700,"price_cents":11990,"annual_price_cents":122298,"active":true,'
        '"features":["700 créditos por mês (acumulam)","Tudo do Pro"],'
        '"pending":["Maior limite de gerações simultâneas","Maior armazenamento","Processamento prioritário","Recursos avançados de produção"]},'
        '{"id":"agency","name":"Agency","monthly_credits":1600,"price_cents":24990,"annual_price_cents":254898,"active":true,'
        '"features":["1.600 créditos por mês (acumulam)","Tudo do Studio"],'
        '"pending":["Espaço de trabalho para equipes","Gestão de clientes","Armazenamento ampliado","Suporte prioritário","Relatórios de produção"]}]'
    )
    # Plano gratuito (sem cobrança): exibido na página de preços.
    FREE_PLAN_JSON: str = Field(
        default='{"id":"free","name":"Gratuito","monthly_credits":0,"price_cents":0,'
        '"features":["30 créditos de boas-vindas (uma única vez)","Comunidade","AI Clips","Meus Projetos e Biblioteca"],'
        '"pending":["Limites de geração do plano gratuito","Marca d’água nas exportações"]}'
    )

    @property
    def docs_enabled(self) -> bool:
        return self.DOCS_ENABLED if self.DOCS_ENABLED is not None else self.ENV != "production"

    def production_errors(self) -> list[str]:
        """Configurações inseguras que impedem a API de subir com ENV=production."""
        if self.ENV != "production":
            return []
        errors = []
        if "dev-only" in self.SECRET_KEY or len(self.SECRET_KEY) < 32:
            errors.append("SECRET_KEY deve ser aleatória e ter ao menos 32 caracteres")
        if self.DATABASE_URL.startswith("sqlite"):
            errors.append("DATABASE_URL deve apontar para PostgreSQL")
        if not self.COOKIE_SECURE:
            errors.append("COOKIE_SECURE deve ser true (HTTPS)")
        if any(o == "*" for o in self.cors_origins) or not self.cors_origins:
            errors.append("CORS_ORIGINS deve listar os domínios do frontend (sem *)")
        if any(u.startswith("http://") for u in (self.API_PUBLIC_URL, self.FRONTEND_URL)):
            errors.append("API_PUBLIC_URL e FRONTEND_URL devem usar https://")
        if self.CELERY_TASK_ALWAYS_EAGER:
            errors.append("CELERY_TASK_ALWAYS_EAGER deve ser false (use o worker)")
        if self.RATE_LIMIT_ENABLED is False:
            errors.append("RATE_LIMIT_ENABLED deve ser true")
        if self.STORAGE_PROVIDER == "local" and not self.STORAGE_LOCAL_SHARED:
            errors.append("STORAGE_PROVIDER=local exige volume compartilhado entre API e workers (STORAGE_LOCAL_SHARED=true); "
                          "em hospedagem gerenciada use STORAGE_PROVIDER=r2")
        if self.STORAGE_PROVIDER == "r2" and not all((self.R2_ACCOUNT_ID, self.R2_ACCESS_KEY_ID, self.R2_SECRET_ACCESS_KEY, self.R2_BUCKET)):
            errors.append("STORAGE_PROVIDER=r2 exige R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY e R2_BUCKET")
        if not (self.SMTP_HOST and self.SMTP_FROM):
            errors.append("SMTP_HOST e SMTP_FROM são obrigatórios (recuperação de senha e confirmação de e-mail)")
        if self.GOOGLE_CLIENT_ID and not self.TOKEN_ENCRYPTION_KEY:
            errors.append("TOKEN_ENCRYPTION_KEY é obrigatória quando GOOGLE_CLIENT_ID está configurado")
        if self.PAYMENT_PROVIDER == "asaas" and self.ASAAS_ENV == "sandbox":
            errors.append("ASAAS_ENV=sandbox não pode receber pagamentos em produção")
        if self.PAYMENT_PROVIDER == "mock":
            errors.append("PAYMENT_PROVIDER=mock não pode ser usado em produção")
        if self.provider("transcription") == "deepgram" and not self.DEEPGRAM_API_KEY:
            errors.append("TRANSCRIPTION_PROVIDER=deepgram exige DEEPGRAM_API_KEY")
        if self.provider("tts") == "polly" and not (self.POLLY_ACCESS_KEY_ID and self.POLLY_SECRET_ACCESS_KEY):
            errors.append("TTS_PROVIDER=polly exige POLLY_ACCESS_KEY_ID e POLLY_SECRET_ACCESS_KEY")
        if self.provider("image") == "gemini" and not self.GEMINI_API_KEY:
            errors.append("IMAGE_PROVIDER=gemini exige GEMINI_API_KEY")
        if self.provider("animation") == "runway" and not self.RUNWAY_API_KEY:
            errors.append("ANIMATION_PROVIDER=runway exige RUNWAY_API_KEY")
        if (self.provider("transcription") == "deepgram" or self.provider("tts") == "polly"
                or self.provider("image") == "gemini" or self.provider("animation") == "runway") and self.USD_BRL_RATE <= 0:
            errors.append("USD_BRL_RATE é obrigatório com provedores cobrados em dólar (custo real no relatório financeiro)")
        return errors

    def environment_errors(self) -> list[str]:
        """Servidor publicado em domínio público sem ENV=production deixaria ativas as rotas de simulação de
        pagamento e desligaria as travas de produção: a API não sobe."""
        if self.ENV == "production":
            return []
        from ipaddress import ip_address
        from urllib.parse import urlparse

        def is_private(h: str) -> bool:  # rede local de desenvolvimento
            try:
                return ip_address(h).is_private
            except ValueError:
                return False

        local = ("localhost", "127.0.0.1", "::1", "0.0.0.0", "testserver")
        public = [u for u in (self.API_PUBLIC_URL, self.FRONTEND_URL)
                  if (h := (urlparse(u).hostname or "")) and h not in local and not is_private(h) and not h.endswith((".localhost", ".test", ".local"))]
        if public:
            return [f"ENV={self.ENV} com endereço público ({', '.join(public)}): use ENV=production"]
        return []

    def asaas_errors(self) -> list[str]:
        """Configuração do Asaas inconsistente: impede o uso do gateway (nunca cai em outro ambiente)."""
        if self.PAYMENT_PROVIDER != "asaas":
            return []
        errors = []
        url = self.ASAAS_API_URL.rstrip("/")
        key = self.ASAAS_API_KEY.get_secret_value().strip() if self.ASAAS_API_KEY else ""
        # Ambiente de testes nunca aponta para o Asaas de produção.
        if self.ENV == "test" and self.ASAAS_ENV != "sandbox":
            errors.append("Testes automatizados só podem usar ASAAS_ENV=sandbox")
        # Mistura de chave e ambiente (prefixos oficiais: $aact_hmlg_ Sandbox, $aact_prod_ produção).
        if self.ASAAS_ENV == "sandbox" and key.startswith("$aact_prod_"):
            errors.append("Chave de produção do Asaas configurada com ASAAS_ENV=sandbox")
        if self.ASAAS_ENV == "production" and key.startswith("$aact_hmlg_"):
            errors.append("Chave Sandbox do Asaas configurada com ASAAS_ENV=production")
        if self.ASAAS_ENV == "sandbox" and url != "https://api-sandbox.asaas.com/v3":
            errors.append("ASAAS_API_URL deve ser https://api-sandbox.asaas.com/v3 quando ASAAS_ENV=sandbox")
        if self.ASAAS_ENV == "production" and (url != "https://api.asaas.com/v3" or not self.ASAAS_ALLOW_PRODUCTION):
            errors.append("Pagamentos reais do Asaas não estão liberados (ASAAS_ALLOW_PRODUCTION)")
        if not (self.ASAAS_API_KEY and self.ASAAS_API_KEY.get_secret_value().strip()):
            errors.append("ASAAS_API_KEY não configurada")
        tok = self.ASAAS_WEBHOOK_TOKEN.get_secret_value() if self.ASAAS_WEBHOOK_TOKEN else ""
        if not 32 <= len(tok) <= 255:
            errors.append("ASAAS_WEBHOOK_TOKEN deve ter entre 32 e 255 caracteres")
        elif self.ASAAS_API_KEY and tok == self.ASAAS_API_KEY.get_secret_value():
            errors.append("ASAAS_WEBHOOK_TOKEN não pode ser igual à chave da API")
        return errors

    def production_warnings(self) -> list[str]:
        """Integrações sem credenciais: a API sobe, mas o recurso fica indisponível (nunca simulado)."""
        if self.ENV != "production":
            return []
        warnings = []
        if self.PAYMENT_PROVIDER == "mock":
            warnings.append("PAYMENT_PROVIDER=mock: compras e assinaturas ficam indisponíveis em produção")
        if self.AI_PROVIDER_MODE == "mock":
            warnings.append("AI_PROVIDER_MODE=mock: gerações com provedores simulados ficam bloqueadas em produção")
        if self.provider("media_import") != "ytdlp":
            warnings.append("MEDIA_IMPORT_PROVIDER não configurado: importação por link (YouTube/Twitch) indisponível")
        if not (self.GOOGLE_CLIENT_ID and self.GOOGLE_CLIENT_SECRET):
            warnings.append("GOOGLE_CLIENT_ID/SECRET não configurados: conexão de canais do YouTube indisponível")
        if not self.YOUTUBE_API_KEY:
            warnings.append("YOUTUBE_API_KEY não configurada: Caçador de Ideias indisponível")
        if self.STORAGE_PROVIDER == "local":
            warnings.append("STORAGE_PROVIDER=local: arquivos em um único servidor; faça backup do volume ou migre para R2")
        return warnings

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def provider(self, kind: str) -> str:
        explicit = getattr(self, f"{kind.upper()}_PROVIDER")
        if explicit:
            return explicit
        if self.AI_PROVIDER_MODE == "mock":
            return "mock"
        return {"llm": "anthropic"}.get(kind, "none")


@lru_cache
def get_settings() -> Settings:
    # ENV=test definido no processo (tests/conftest.py): ignora .env e .env.local, para que nenhuma
    # credencial real do desenvolvedor chegue aos testes automatizados.
    if os.environ.get("ENV") == "test":
        return Settings(_env_file=None)
    return Settings()
