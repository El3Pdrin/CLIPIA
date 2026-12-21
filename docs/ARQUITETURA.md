# Arquitetura técnica do CLIPIA

Visão de engenharia: componentes, comunicação, jobs e filas, armazenamento, autenticação, banco de dados e segurança. Tudo abaixo corresponde ao código do repositório (commit-base `b8af120`).

## 1. Componentes

| Componente | Tecnologia | Onde |
|---|---|---|
| Frontend | Next.js 16, React 19, TypeScript 6, TanStack React Query, react-hook-form + zod, Radix UI, Tailwind 4 | `frontend/` |
| API | Python 3.12, FastAPI 0.115, Uvicorn, Pydantic 2 | `backend/app/main.py`, `backend/app/api/` |
| Regras de negócio | Módulos de serviço | `backend/app/services/` |
| Integrações externas | Adaptadores ("providers") | `backend/app/providers/` |
| Banco | PostgreSQL 16 + SQLAlchemy 2 + Alembic (18 migrations) | `backend/app/models.py`, `backend/alembic/versions/` |
| Filas e tarefas | Celery 5.4 + Redis 7 | `backend/app/workers/` |
| Vídeo | FFmpeg / ffprobe | `backend/app/media/ffmpeg.py` |
| Arquivos | Disco local compartilhado ou Cloudflare R2 (API S3) | `backend/app/providers/storage.py` |
| Orquestração | Docker Compose | `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile` |

```mermaid
flowchart LR
    U[Navegador] -->|HTTPS| FE[Frontend Next.js]
    U -->|HTTPS com cookie| API[API FastAPI]
    U <-->|WebSocket /chat/ws| API
    API --> DB[(PostgreSQL)]
    API --> R[(Redis)]
    API --> ST[(Arquivos: local ou R2)]
    BEAT[Celery beat] --> R
    R --> W1[worker: fila default<br/>jobs de IA e render]
    R --> W2[worker-maintenance<br/>limpeza, YouTube, lotes]
    R --> W3[worker-billing<br/>reconciliação]
    W1 --> DB & ST
    W2 --> DB
    W3 --> DB
    W1 --> AI[Anthropic · Deepgram · Polly · Gemini · Runway · yt-dlp]
    W2 --> YT[Google OAuth / YouTube APIs]
    API <--> ASAAS[Asaas: checkout e webhook]
    W3 --> ASAAS
    API --> SMTP[SMTP]
```

### Comunicação entre as peças
- **Frontend → API:** `fetch` direto para `NEXT_PUBLIC_API_URL` com `credentials: "include"` (`frontend/lib/api.ts`). O Next.js não tem rotas de API nem middleware; a proteção de páginas no frontend é apenas visual (`components/app-shell.tsx`). **Toda autorização real está no backend.**
- **Progresso de jobs e pagamentos:** polling do React Query (`frontend/hooks/use-projects.ts`, `use-credits.ts`).
- **Tempo real:** um único WebSocket `/api/v1/chat/ws` (chat e notificações), com fan-out entre instâncias por Redis pub/sub (`services/realtime.py`, canal `clipia:chat:events`). Sem Redis cai para memória (um processo só — desenvolvimento).
- **Trabalho pesado:** a API cria o job e o enfileira; workers executam (`services/jobs.py:enqueue`). Em desenvolvimento, `CELERY_TASK_ALWAYS_EAGER=true` executa na própria API.

## 2. Estrutura do código

```
backend/app/
├── main.py              # app, middlewares (request id, headers, CORS), handlers de erro, /health/ready
├── core/
│   ├── config.py        # Settings (variáveis), provider(kind), production_errors(), asaas_errors()
│   ├── db.py            # engine/sessão
│   ├── deps.py          # current_user, admin_user, idempotency_key, require_tool
│   ├── security.py      # bcrypt, JWT, assinaturas
│   ├── ratelimit.py     # limites por Redis (fallback memória)
│   └── errors.py        # DomainError, UserInputError, TechnicalError, ProviderError...
├── api/                 # rotas (11 routers, prefixo /api/v1) — ver ENDPOINTS.md
├── services/            # regras de negócio
├── providers/           # integrações externas e mocks
├── media/ffmpeg.py      # cortes, legendas, montagem de histórias e vídeos do YouTube
├── workers/             # celery_app.py (filas e beat), tasks.py, healthcheck.py
├── models.py            # tabelas
└── schemas.py           # contratos Pydantic de entrada/saída
```

| Serviço (`backend/app/services/`) | Responsabilidade |
|---|---|
| `jobs.py` | Ciclo de vida dos jobs, reserva/captura/reembolso, descarte de saídas, reaper, custo interno |
| `credits.py` | Carteira, extrato imutável, lotes, reservas |
| `pricing.py`, `cost_engine.py` | Preços em créditos (editáveis), orçamentos, custo real e modo variável |
| `payments.py`, `subscriptions.py`, `entitlements.py`, `credit_alerts.py`, `billing_monitor.py` | Pagamentos, assinaturas, permissões por plano, alertas, monitor de cobrança |
| `clips.py`, `media_import.py` | AI Clips e importação por link |
| `stories.py`, `animation.py`, `characters.py` | AI Video 3D, animação por IA, personagens |
| `youtube*.py` (9 módulos) | Canais/OAuth, ideias, moldes, estilos, produção, publicação, analytics, lotes |
| `community.py`, `chat.py`, `moderation.py`, `notifications.py`, `realtime.py`, `mailer.py` | Social, mensagens, moderação de denúncias, avisos, tempo real, e-mail |
| `maintenance.py`, `audit.py`, `library.py` | Limpezas periódicas, auditoria de admin, biblioteca de arquivos |

Frontend: páginas em `frontend/app/` — públicas (`/`, `/precos`, `/termos`, `/privacidade`), autenticação (`(auth)/cadastro`, `login`, `confirmar-email`, `recuperar-senha`, `redefinir-senha`), área logada (`app/...`: clips, stories, personagens, youtube/*, comunidade, chat, projetos, biblioteca, calendario, historico, creditos, notificacoes, configuracoes, ajuda) e painel (`admin/...`). Componentes por área em `frontend/components/`, acesso à API em `frontend/lib/` e `frontend/hooks/`.

## 3. Jobs, filas e tarefas agendadas

**Job** = registro em `generation_jobs` + execução no worker. Tipos e handlers em `services/jobs.py` (`JOB_LABELS`, `_handlers()`):

| Tipo | Handler | Produto |
|---|---|---|
| `clips_import`, `clips_process`, `clips_render` | `media_import.handle_import`, `clips.handle_process`, `clips.handle_render` | AI Clips |
| `story_script`, `story_generate`, `story_edit` | `stories.handle_*` | AI Video 3D |
| `yt_idea_analysis`, `yt_style_analysis` | `youtube_ideas.handle_analysis`, `youtube_styles.handle_analysis` | Estúdio YouTube |
| `yt_script`, `yt_script_tool`, `yt_produce`, `yt_scene_image`, `yt_thumbnail`, `yt_metadata`, `yt_auto` | `youtube_production.handle_*` | Estúdio YouTube |

Garantias:
- Criação + reserva de créditos na mesma transação (`create_job`), chave de idempotência única por usuário.
- Um job pago por projeto (`assert_project_idle`, `SELECT … FOR UPDATE`).
- Execução única: `run_job` só roda se mudar `queued → running`.
- Celery: `acks_late`, `reject_on_worker_lost`, prefetch 1; limite de 6 h por job (soft 5h45).
- Heartbeat no Redis a cada 60 s; sem sinal por 10 min → falha técnica com reembolso (`fail_if_orphaned`).
- Resultado que chega depois do encerramento é descartado (`late_result`).

**Filas:** `default` (jobs de usuário/render), `maintenance` (rotinas, YouTube, lotes), `billing` (reconciliação, concorrência 1).

**Beat** (`workers/celery_app.py`):

| Tarefa | Frequência | Fila |
|---|---|---|
| `jobs.reap` — jobs parados/órfãos | 15 min | maintenance |
| `chat.cleanup_attachments` | 1 h | maintenance |
| `maintenance.cleanup_storage` — pastas de trabalho, projetos excluídos há 7 dias, segmentos de animação guardados | 1 h | maintenance |
| `subscriptions.expire` | 1 h | maintenance |
| `credits.lots_tick` — expiração de lotes e créditos mensais do plano anual | 1 h | maintenance |
| `payments.reconcile` (trava Redis, orçamento de 10 min) | 30 min | billing |
| `billing.heartbeat` | 5 min | billing |
| `youtube.sync_channels`, `youtube.sync_analytics` | 1 h | maintenance |
| `youtube.process_publications`, `youtube.batch_tick` | 1 min | maintenance |

## 4. Armazenamento de arquivos

- `STORAGE_PROVIDER=local` (padrão): diretório `STORAGE_LOCAL_DIR`; URLs temporárias assinadas por HMAC servidas pela própria API (`GET /api/v1/files/local`). Em produção com vários containers exige volume compartilhado (`STORAGE_LOCAL_SHARED=true`).
- `STORAGE_PROVIDER=r2`: Cloudflare R2 via boto3, URLs pré-assinadas (`SIGNED_URL_TTL_SECONDS`).
- Chaves seguem `users/{user_id}/projects/{project_id}/<tipo>/<id>-<job_id>.<ext>`; o id do job na chave permite descartar saídas de jobs que falharam. Proteção contra path traversal em `_safe_key`.
- Metadados em `video_assets` (tipo, tamanho, duração, `is_mock`).

## 5. Autenticação e autorização

- Senha: bcrypt (12 rounds), 8–128 caracteres; login em tempo constante; limite por conta (10 em 15 min) e por IP.
- Sessão: JWT HS256 (`SECRET_KEY`), validade `ACCESS_TOKEN_MINUTES` (padrão 24 h), **somente** em cookie `access_token` httpOnly, SameSite=lax, `Secure` em produção. O header `Authorization: Bearer` também é aceito (`core/deps.py`).
- Revogação: claim `tv` = `users.token_version`, incrementado em logout, troca e redefinição de senha.
- Confirmação de e-mail (token de 48 h) libera os créditos de boas-vindas; o login não exige e-mail confirmado.
- Redefinição de senha: token aleatório com hash SHA-256 no banco, validade 1 h, enviado por SMTP.
- Papéis: `user` e `admin` (`admin_user` em todas as rotas `/admin`). O primeiro admin é promovido por SQL (ver [DEPLOY.md](DEPLOY.md)).
- Posse de recursos: `owned_project` (`api/user_routes.py`) e funções `get_owned` nos serviços do YouTube, comunidade e lotes.
- Permissão por plano: `require_tool` e `entitlements.check_job` — **desligado por padrão** (`PLAN_ACCESS_ENFORCED=0`).

## 6. Banco de dados

PostgreSQL 16 em produção; SQLite apenas nos testes rápidos. Migrations lineares `0001` → `0018` (`backend/alembic/versions/`). Comandos em [ONBOARDING.md](ONBOARDING.md).

| Grupo | Tabelas | Observações |
|---|---|---|
| Usuários | `users`, `user_profiles`, `user_blocks`, `notification_preferences` | `users.role`, `is_blocked`, `token_version`, `reset_token_hash` |
| Projetos e mídia | `video_projects`, `video_scenes`, `video_assets`, `video_edits` | Exclusão lógica em projetos; cenas com `meta` (ex.: `animate`, `anim_key`), `dirty`; assets com `is_mock`. Segmentos de animação guardados usam `video_assets` com `kind` `anim_cache`/`anim_cache_img` (ocultos ao usuário) |
| Personagens | `video_characters` | Foto de referência em `reference_asset_id` |
| Jobs | `generation_jobs` | Estado, etapa, progresso, `cost_credits`, `idempotency_key` (único por usuário), `provider_cost_cents`, `error_code`, `refund_status`, `is_mock` |
| Créditos | `credit_wallets`, `credit_transactions`, `credit_reservations`, `credit_lots` | Extrato imutável (no PostgreSQL um trigger impede UPDATE/DELETE em `credit_transactions`); FKs `RESTRICT` |
| Pagamentos | `payments`, `billing_customers`, `webhook_events`, `billing_runs` | Campos de reconciliação (`reconcile_attempts`, `next_reconcile_at`, `reconcile_state`), `is_test` |
| Assinaturas | `subscriptions`, `subscription_changes` | Uma por usuário; upgrade pendente único |
| Configuração | `app_settings`, `provider_configs`, `admin_audit_logs` | Preços/planos editados no admin; provedores ligados/desligados; auditoria |
| Notificações | `notifications` | `dedupe_key` único por usuário |
| Comunidade | `community_*` (9 tabelas) | Posts, views, shares, likes, comentários, follows, denúncias |
| Chat | `chat_*` (7 tabelas) | Salas, membros, mensagens, reações, anexos, leituras, denúncias |
| YouTube | `youtube_*` (12 tabelas) | Canais e credenciais criptografadas (Fernet), ideias, moldes, estilos, publicações, cotas, métricas, lotes |

Planos e pacotes **não** são tabelas: vêm de `PLANS_JSON`/`PACKAGES_JSON`/`FREE_PLAN_JSON` em `config.py`, sobreponíveis pelo admin via `app_settings`.

Histórico das migrations: 0001 base (plataforma, créditos, comunidade) · 0002 chat · 0003 preferências de notificação · 0004 assinaturas · 0005 configurações comerciais · 0006–0012 Estúdio YouTube · 0013 publicações na comunidade · 0014 créditos acumulativos e ciclo anual · 0015 Asaas · 0016 permissões por plano e upgrade proporcional · 0017 `billing_runs` · 0018 reconciliação com backoff e upgrade idempotente.

## 7. Segurança e confiabilidade

| Área | Implementação |
|---|---|
| Rate limit | Redis (fallback memória): 120 req/min geral, 10/min em auth; limitadores para generate, upload, webhook, checkout, busca do YouTube, chat e comunidade. `X-Forwarded-For` só com `TRUSTED_PROXY_HOPS` |
| CORS e cabeçalhos | Allowlist `CORS_ORIGINS`; API com CSP `default-src 'none'`, `nosniff`, `X-Frame-Options DENY`, HSTS com `COOKIE_SECURE`; WebSocket valida `Origin` |
| Uploads | Clips: mp4/mov/webm/mkv, magic bytes, `MAX_UPLOAD_MB` (2048), `MAX_UPLOAD_MINUTES` (180); imagens validadas e reprocessadas com Pillow |
| SSRF | Prévia de links do chat bloqueia IPs privados; importação aceita só hosts do YouTube/Twitch |
| Segredos | Somente variáveis de ambiente; `SecretStr` no Asaas; tokens OAuth criptografados; testes ignoram `.env` |
| Travas de inicialização | `production_errors()`, `environment_errors()` e `asaas_errors()` impedem a API de subir com configuração insegura |
| Logs | JSON opcional (`LOG_JSON`), `X-Request-ID`, erro 500 genérico com id; e-mail do destinatário não é logado |
| Auditoria | `admin_audit_logs` para ações de admin (preços exigem motivo) |

Pontos ainda abertos (também listados no [documento mestre](DOCUMENTACAO_COMPLETA_CLIPIA_PARA_SOCIO.md#112-vulnerabilidades-e-pontos-que-precisam-de-auditoria)): sem 2FA/refresh token; uma única `SECRET_KEY` para vários fins; sem token CSRF (SameSite=lax + CORS); `'unsafe-inline'` na CSP do frontend; senha padrão do Postgres no compose; sem monitoramento externo/backup automatizado; sem CI; nunca houve pentest.
