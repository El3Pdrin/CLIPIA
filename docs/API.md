# API

Base: `http://localhost:8000/api/v1` · OpenAPI interativo: `/docs` (Swagger) e `/openapi.json` — desativados em produção (reative com `DOCS_ENABLED=true`).
Deploy e variáveis de produção: [DEPLOY.md](DEPLOY.md). **Lista completa e atualizada de todas as rotas (233), gerada do código:** [ENDPOINTS.md](ENDPOINTS.md).
Schemas completos: `backend/app/schemas.py`. Este documento descreve contratos e regras; quando houver divergência, vale o código e o `/openapi.json`.

## Autenticação
- JWT HS256 enviado em cookie `httpOnly` `access_token` (SameSite=Lax) **ou** `Authorization: Bearer <token>`. Logout, troca e redefinição de senha revogam as sessões (claim `tv` = `users.token_version`).
- O frontend usa `fetch(..., { credentials: "include" })`. Nenhuma chave de provedor chega ao navegador.
- Erros de domínio: `{"detail": "mensagem", "code": "codigo_estavel", ...extras}` (`backend/app/main.py`, `backend/app/core/errors.py`); validação: `{"detail": [...]}` (422). Códigos HTTP: 400, 401, 402 (`insufficient_credits`, com `required` e `balance`), 403 (`forbidden`, `plan_required`), 404, 409 (`conflict`, `project_busy`), 422 (`user_input_error` e validação), 429 (rate limit), 502 (falha técnica de provedor — mensagem genérica; o job é reembolsado), 503 (`provider_not_configured`: provedor aguardando configuração ou desligado pelo admin; nada é cobrado).
- Use o campo `code` (não o texto) para tratar erros no cliente.
- Rotas que criam cobranças/pagamentos aceitam header `Idempotency-Key` (string ≤100). Mesma chave → mesma resposta, nunca dupla cobrança.

## Endpoints

### Sistema
| Método | Rota | Descrição |
|---|---|---|
| GET | `/health` | liveness (processo ativo) |
| GET | `/health/ready` | readiness: verifica o banco; `503` se indisponível |
| GET | `/system/config` | `{brand_name, ai_provider_mode, payment_provider, providers:{llm,image,animation,tts,transcription,storage,payment:{provider,mode,configured,label}}}` |

### Auth
| Método | Rota | Corpo → Resposta |
|---|---|---|
| POST | `/auth/register` | `RegisterIn{email,password,name,accept_terms}` → `AuthOut{user:MeOut}` (o token vai **só** no cookie httpOnly, nunca no corpo) |
| POST | `/auth/email/verify` | `{token}` → confirma o e-mail e libera os créditos de boas-vindas (uma vez por e-mail) |
| POST | `/auth/email/resend` | reenvia o e-mail de confirmação (limite de 3 por hora) |
| POST | `/auth/login` | `LoginIn` → `AuthOut` |
| POST | `/auth/logout` | → 204 |
| GET | `/auth/me` | → `MeOut{id,email,role,is_blocked,created_at,profile{name,avatar_url,locale},balance,reserved,unread_notifications}` |
| POST | `/auth/password/forgot` | `{email}` → 202 (sempre) |
| POST | `/auth/password/reset` | `{token,new_password}` → 204 |
| PATCH | `/users/me` | `ProfileUpdateIn` → `MeOut` |
| GET | `/users/me/stats` | `{clips_projects,stories_projects,videos_processed,clips_generated,stories_completed,minutes_processed,credits_consumed_30d}` (dados reais do usuário) |
| POST | `/users/me/password` | `{current_password,new_password}` → 204 |

### Créditos
| GET | `/credits/wallet` | `{balance,reserved}` |
|---|---|---|
| GET | `/credits/transactions?limit=50&offset=0&kind=entradas\|consumo\|estornos&tool=clipes\|video_3d` | `{items:TransactionOut[],total}`; cada item traz `tool` (ferramenta que consumiu) |
| GET | `/credits/packages` | `PackageOut[]` `{id,name,credits,price_cents,price_label,price_per_credit_cents}` |
| GET | `/credits/pricing` | `PricingOut` tabela de consumo |

### Pagamentos (gateway principal: Asaas)
| Método | Rota | Descrição |
|---|---|---|
| POST | `/payments/checkout` | `CheckoutIn{package_id, method: "pix"\|"card"\|"boleto", cpf_cnpj?}` + `Idempotency-Key` → `PaymentOut` (`pix_qr_code`/`pix_qr_code_base64` no Pix; `checkout_url` para cartão; `bank_slip_url` e `due_date` no boleto). `cpf_cnpj` só no primeiro pagamento (enviado ao Asaas, não armazenado). Pacotes exigem assinatura ativa ou em atraso (`ADDON_REQUIRES_SUBSCRIPTION`) |
| GET | `/payments/billing-profile` | indica se o cadastro de cobrança (cliente no gateway) já existe |
| GET | `/payments` | `PaymentOut[]` |
| GET | `/payments/{id}` | `PaymentOut` (reconsulta o gateway se pendente) |
| POST | `/payments/{id}/mock-approve` | somente pagamento de teste (provedor `mock` ou Asaas Sandbox); 404 em produção |
| POST | `/payments/webhook/asaas` | público; header `asaas-access-token` = `ASAAS_WEBHOOK_TOKEN`; dedupe pelo id do evento; status sempre reconsultado na API do Asaas; 503 em falha temporária (o Asaas reenvia) |
| POST | `/payments/webhook/mercadopago` | **legado**; valida `x-signature`; pagamentos antigos do Mercado Pago ficam somente leitura |

Créditos só entram após confirmação válida do gateway (nunca pelo retorno à página de sucesso). Detalhes: [FINANCEIRO.md](FINANCEIRO.md).

### Assinatura (uma por usuário)
| Método | Rota | Descrição |
|---|---|---|
| GET | `/subscriptions/plans` | público → planos ativos com preço mensal/anual, desconto, créditos, benefícios e `pending` (em breve) |
| GET | `/subscriptions/free-plan` | público → plano gratuito |
| GET | `/subscriptions/me` | `{subscription \| null}` (reconsulta o gateway enquanto `pending`) |
| POST | `/subscriptions` | `SubscribeIn{plan_id, billing_cycle: "monthly"\|"annual", method, cpf_cnpj?}` + `Idempotency-Key` → cria a assinatura no Asaas e devolve o link/QR da primeira cobrança |
| POST | `/subscriptions/change-plan` | `ChangePlanIn{plan_id}` + `Idempotency-Key` → downgrade (ou mesmo valor) agendado para a próxima cobrança |
| GET | `/subscriptions/upgrade-quote?plan_id=` | valor proporcional do upgrade (mínimo `UPGRADE_MIN_CHARGE_CENTS`) e créditos proporcionais |
| POST | `/subscriptions/upgrade` | `UpgradeIn{plan_id, method, cpf_cnpj?}` + `Idempotency-Key` → cobrança avulsa da diferença; créditos após confirmação; um upgrade pendente por assinatura |
| POST | `/subscriptions/cancel` | cancela no gateway e mantém o plano até `current_period_end` |
| POST | `/subscriptions/mock-charge` | somente teste (mock ou Sandbox); 404 em produção |
| GET | `/access` | ferramentas liberadas pelo plano e estado de pagamento (`ok`/`grace`/`blocked`); só restringe com `PLAN_ACCESS_ENFORCED=1` |

- Ciclos mensal ou anual (15% de desconto nos planos padrão); no anual os créditos entram 1/12 por mês.
- Créditos de assinatura acumulam e, com as configurações padrão, não expiram.
- Planos: `PLANS_JSON`; pacotes: `PACKAGES_JSON`; ambos editáveis em `/admin/precos`. Migrations `0004`, `0014`–`0018`.

### Projetos e jobs
| GET | `/projects?type=clips|stories|youtube&status=processing|completed|failed|draft&published&youtube=published|scheduled|unpublished&has_script&limit&offset` | `{items,total}`; cada item traz também `thumbnail_url, duration_seconds, channel, credits_used, files, youtube_status, community_published` |
| GET | `/library/assets?category=youtube_videos|thumbnails|narrations|scenes|videos_3d|clips&limit&offset` | arquivos do usuário por categoria, com projeto de origem e URL assinada |
|---|---|---|
| POST | `/projects` | `{type,title}` → `ProjectOut` |
| GET | `/projects/{id}` | `ProjectDetailOut{...,scenes,assets,jobs}` |
| PATCH | `/projects/{id}` | `{title}` → `ProjectOut` |
| DELETE | `/projects/{id}` | 204 (soft delete) |
| GET | `/jobs?limit&offset` | `{items:JobOut[],total}` (histórico) |
| GET | `/jobs/{id}` | `JobOut` (polling de progresso) |
| GET | `/files/{asset_id}/url` | `{url, expires_in, is_mock}` URL assinada |

### AI Clips
| POST | `/clips/projects/{id}/upload` | multipart `file` (mp4/mov/webm/mkv) → `AssetOut` |
|---|---|---|
| POST | `/clips/projects/{id}/import/check` | `{url, platform:"youtube"\|"twitch"}` → valida o link e confirma que o vídeo existe e é público (oEmbed do YouTube / Helix da Twitch). Não baixa nem cobra |
| POST | `/clips/projects/{id}/import` | `{url, platform, rights_confirmed:true}` + `Idempotency-Key` → job `clips_import` (custo 0). Ao concluir, cria o vídeo de origem e o projeto segue o fluxo normal (orçamento → processamento). Falha não cria vídeo nem conta como clipe. `503` se `MEDIA_IMPORT_PROVIDER` não estiver configurado; `409` se já houver job ativo no projeto |
| POST | `/clips/projects/{id}/quote` | `ClipsProcessIn` → `QuoteOut` |
| POST | `/clips/projects/{id}/process` | `ClipsProcessIn` + `Idempotency-Key` → `JobOut` (reserva créditos) |
| PATCH | `/clips/clips/{scene_id}?dry_run=true` | `ClipUpdateIn` → `EditQuoteOut` (dry run) ou `SceneOut` |
| POST | `/clips/clips/{scene_id}/render` | + `Idempotency-Key` → `JobOut` (cobra só o adicional calculado) |

### AI Stories
| POST | `/stories/projects/{id}/script` | `StoryScriptIn` → `JobOut` (gera roteiro via LLM; gratuito até o limite por projeto) |
|---|---|---|
| PUT | `/stories/projects/{id}/script` | `StoryScriptUpdateIn{title,logline,scenes[]}` → `ProjectDetailOut` (grátis). Cada cena aceita `animate: bool` ("Animar com IA") |
| POST | `/stories/projects/{id}/quote` | → `QuoteOut` |
| POST | `/stories/projects/{id}/generate` | + `Idempotency-Key` → `JobOut`. Custo = preço base pela duração + `PRICE_ANIMATION_PER_SECOND` × segundos animados das cenas com `animate: true` (2–10 s por cena) |
| POST | `/stories/projects/{id}/edits` | `StoryEditIn{edit_type,scene_id?,payload,dry_run}` → `EditQuoteOut` se dry_run, senão `JobOut` |

### Personagens
`GET/POST /characters`, `GET/PATCH/DELETE /characters/{id}` — `CharacterIn{name,description,visual_traits,voice}`.
`POST /characters/{id}/reference` (multipart `file`, imagem até 10 MB, redimensionada para 1536 px) e `DELETE /characters/{id}/reference`: foto de referência usada na geração de imagens (até 4 personagens por cena). A imagem antiga só é apagada depois que a nova é salva.

### Notificações
`GET /notifications?limit&offset&unread_only&category` → `{items,total,unread}` (cada item traz `category`) · `POST /notifications/{id}/read` · `POST /notifications/read-all`.

- Categorias: `social` (follow, like, comment, reply), `chat` (chat_reply, chat_mention), `projects` (job_succeeded, job_failed, post_published), `billing` (payment_*, credits_adjusted, refund — **obrigatória**), `admin` (admin_notice — **obrigatória**).
- `GET /notifications/preferences` → `{categories:[{key,label,description,locked,enabled}]}` · `PATCH /notifications/preferences` `{prefs:{social:false}}` (categorias obrigatórias são ignoradas; desconhecidas → 422).
- Sem duplicatas: `dedupe_key` + unique `(user_id, dedupe_key)` (ex.: `job_succeeded:{job}`, `payment_approved:{pagamento}`, `chat_mention:{msg}`).
- Tempo real: após o **commit**, o WebSocket `/chat/ws` (conexão única do app) recebe `{"type":"notification.created","notification":{...}}`; em avisos administrativos, `{"type":"notifications.refresh"}`. Rollback descarta o evento. Sem WebSocket, o sino faz polling a cada 60 s.
- Menções no bate-papo: `@username` (até 5 por mensagem; ignora o autor, contas bloqueadas e quem bloqueou o autor).
- Admin: `POST /admin/announcements` `{title, body?, link?}` (link só interno, começando com `/`) → `{recipients}`; registrado na auditoria (`notification.announce`).
- Migration: `0003` (`notification_preferences`).

### Admin (role `admin`, verificado no backend; toda ação gera `admin_audit_logs`)
| GET | `/admin/dashboard` | métricas (usuários, receita, jobs, falhas, custos) |
|---|---|---|
| GET | `/admin/users?q=&limit&offset` | `{items:[UserOut+balance],total}` |
| GET | `/admin/users/{id}` | usuário + carteira + últimas transações/pagamentos/jobs |
| POST | `/admin/users/{id}/block` · `/unblock` | `{reason}` |
| POST | `/admin/users/{id}/credits` | `{amount (±), reason ≥10}` + `Idempotency-Key` |
| GET | `/admin/jobs?status=&limit&offset` | jobs com logs |
| GET | `/admin/jobs/{id}` | job completo (logs de provedores e etapas) |
| POST | `/admin/jobs/{id}/refund` | `{reason}` — só falha técnica; idempotente |
| GET | `/admin/incidents` | jobs com falha técnica e status de reembolso |
| GET | `/admin/payments?status=` | pagamentos |
| GET | `/admin/finance` | receita aprovada, estornos, créditos emitidos/consumidos/reembolsados |
| GET | `/admin/costs` | custos estimados por provedor/tipo |
| GET | `/admin/providers` · PUT `/admin/providers/{kind}` | status e config não-secreta |
| GET | `/admin/audit-logs?limit&offset` | auditoria |
| GET | `/admin/metrics?days=7..90` | séries diárias (`signups`, `revenue_cents`, `credits_consumed`, `jobs`, `posts`, `chat_messages`) + totais (MRR, assinaturas ativas, consumo por ferramenta, comunidade, denúncias abertas). Valores de teste não entram em receita |
| GET | `/admin/reports?status=open\|resolved\|dismissed&target_type=post\|comment\|message&limit&offset` | fila de moderação agrupada por conteúdo `{items,total,summary}` (conteúdo, autor, motivos e denúncias) |
| GET | `/admin/reports/summary` | `{post,comment,message,total}` abertas |
| POST | `/admin/reports/resolve` | `{target_type,target_id,action:"remove"\|"dismiss",reason,block_author}` → encerra todas as denúncias abertas do conteúdo; `remove` oculta o conteúdo, avisa o autor (notificação `moderation`) e, opcionalmente, bloqueia a conta. Auditado |
| POST | `/admin/community/posts/{id}/restore` | `{reason}` restaura publicação removida (comentários/mensagens removidos não voltam) |
| GET | `/admin/subscriptions?status=` | assinaturas com usuário |
| GET | `/admin/reconciliation/manual` · POST `/admin/reconciliation/{kind}/{id}/retry` · `/admin/reconciliation/{kind}/{id}/resolve` | fila de revisão manual da reconciliação de pagamentos (após 8 tentativas automáticas) |
| GET | `/admin/monitoring/billing` | saúde do worker de cobrança (heartbeat, última rodada de reconciliação, Redis) |
| GET | `/admin/pricing` | custos editáveis (`values[{key,label,group,min,max,default,value,overridden}]`), `packages`, `plans` |
| PUT | `/admin/pricing` | `{values?:{CHAVE:int\|null}, packages?, plans?, reset_packages?, reset_plans?, reason}` — `null`/reset volta ao padrão do ambiente. Vale para novas cobranças (cache de até 15 s em outras instâncias); auditado com antes/depois. Tabela `app_settings` (migration `0005`) |

### Comunidade (`/community`) — autenticado, nunca consome créditos
| Método | Rota | Descrição |
|---|---|---|
| GET | `/community/categories` | `CategoryOut[]` `{slug,name}` (seed automático) |
| GET | `/community/feed?filter=for_you\|recent\|popular\|liked\|viewed\|3d\|clips\|following&limit≤30&offset` | `{items:PostOut[], next_offset}` — só posts `public`/`active` de contas não bloqueadas |
| POST | `/community/posts` | `PostPublishIn{project_id,asset_id,title,description,category,thumbnail_asset_id?,visibility}` → `PostOut`. Verifica propriedade; só assets `render`/`clip` de vídeo; 1 post por asset (409) |
| GET | `/community/posts/mine?project_id` | posts do usuário (inclui `project_id`/`asset_id`) |
| GET/PATCH/DELETE | `/community/posts/{id}` | ver / editar (título, descrição, categoria, visibilidade) / remover. Autor remove o post (arquivo do projeto é preservado); admin marca `removed` + auditoria |
| POST | `/community/posts/{id}/view` | `{watched_seconds}` → `{counted, view_count}` |
| POST/DELETE | `/community/posts/{id}/like` | idempotente → `{liked, like_count}` |
| POST | `/community/posts/{id}/share` | `{channel}` → `{counted, share_count, url}` |
| GET/POST | `/community/posts/{id}/comments` | lista (top-level, paginada) / cria `{body, parent_id?}` (respostas em 1 nível) |
| GET | `/community/comments/{id}/replies` | respostas |
| DELETE | `/community/comments/{id}` | autor ou admin (auditado) |
| POST/DELETE | `/community/comments/{id}/like` | curtida em comentário |
| POST | `/community/reports` | `{target_type:post\|comment, target_id, reason, details?}` (1 por usuário/alvo) |
| GET | `/community/profiles/{username}` | `PublicProfileOut` (sem e-mail/dados privados) |
| GET | `/community/profiles/{username}/posts` | `{items, next_offset, private}` |
| POST/DELETE | `/community/profiles/{username}/follow` | `{following, followers}` |

`PATCH /users/me` aceita também `username` (único, `^[a-z0-9_.]{3,30}$`, nomes reservados bloqueados), `bio` (≤300) e `is_public`.
`GET /projects` aceita `published=true|false`. `GET /users/me/stats` inclui `followers`, `views_received`, `likes_received`.

**Regras anti-manipulação (configuráveis por env):**
- Visualização válida: tempo realmente assistido ≥ `min(COMMUNITY_VIEW_MIN_SECONDS, duração × COMMUNITY_VIEW_MIN_RATIO)`; não conta o autor, user-agents de bots, tempo maior que a duração, nem carregar thumbnail. 1 por usuário/post a cada `COMMUNITY_VIEW_WINDOW_HOURS` (unique no banco).
- Compartilhamento: 1 contabilizado por usuário/post a cada `COMMUNITY_SHARE_WINDOW_HOURS`.
- Curtidas e seguidores: unique no banco. Notificações com `dedupe_key` (sem duplicatas).
- Rate limit por usuário: `COMMUNITY_COMMENTS_PER_MINUTE`, `COMMUNITY_ACTIONS_PER_MINUTE`.
- "Para você": `(curtidas×3 + comentários×4 + compartilhamentos×5 + views×0,2 + 1) / (idade_h + 2)^1,5`, ×`COMMUNITY_FOLLOW_BOOST` para quem você segue, entre posts dos últimos `COMMUNITY_FOR_YOU_DAYS` dias.

## Comportamento em produção (`ENV=production`)
- A API **não sobe** com configuração insegura (SECRET_KEY fraca, SQLite, `COOKIE_SECURE=false`, CORS `*`, URLs `http://`, `CELERY_TASK_ALWAYS_EAGER=true`, rate limit desligado).
- Provedores simulados são bloqueados: gerações com IA mock retornam `503` (sem cobrar créditos); checkout/assinatura com pagamento mock retornam `503`; `/payments/{id}/mock-approve` e `/subscriptions/mock-charge` retornam `404`.
- Toda resposta traz `X-Request-ID` (aceita o enviado pelo cliente). Erros 500 retornam `{"detail": "Erro interno...", "code": "internal", "request_id": "..."}`, sem stack trace.
- Headers: `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, CSP restritiva e HSTS (quando `COOKIE_SECURE=true`).
- IP do cliente (rate limit/auditoria): `X-Forwarded-For` só é considerado com `TRUSTED_PROXY_HOPS > 0`.

## Tarefas agendadas (Celery beat)
Lista completa (filas, frequências e responsabilidades) em [ARQUITETURA.md](ARQUITETURA.md#3-jobs-filas-e-tarefas-agendadas): `jobs.reap`, `chat.cleanup_attachments`, `maintenance.cleanup_storage`, `subscriptions.expire`, `credits.lots_tick`, `payments.reconcile`, `billing.heartbeat`, `youtube.sync_channels`, `youtube.process_publications`, `youtube.sync_analytics`, `youtube.batch_tick`.

### Estúdio YouTube (`/youtube`) — autenticado, dados apenas do próprio usuário
| Método | Rota | Descrição |
|---|---|---|
| GET | `/youtube/overview` | indicadores e listas da Visão Geral (métricas do YouTube são `null` sem canal sincronizado) |
| GET | `/youtube/channels` | `{available, reason, message, max_channels, scopes, items}`; nunca inclui tokens |
| POST | `/youtube/channels/connect` | devolve `authorization_url` do Google e define o cookie httpOnly do PKCE; 503 sem credenciais |
| GET | `/youtube/oauth/callback` | retorno do Google; redireciona para `/app/youtube/canais?conectado=N` ou `?erro=negado\|escopo\|sem_canal\|limite\|estado\|sessao\|google` |
| POST | `/youtube/channels/{id}/sync` | sincroniza pela API oficial (limite: 1 vez por minuto por canal) |
| POST | `/youtube/channels/{id}/default` | define o canal padrão |
| DELETE | `/youtube/channels/{id}` | desconecta: apaga as credenciais e revoga o token no Google |
| GET | `/youtube/ideas/config` | `{available, message, niches, analysis_cost}` |
| POST | `/youtube/ideas/search` | pesquisa pela YouTube Data API (filtros, `preset`, `sort`, `page_token`); resultados com métricas reais e `opportunity` explicável; 429 ao atingir a cota |
| GET/POST | `/youtube/ideas` | lista / cria ideia salva (`reference` é saneada no backend) |
| PATCH/DELETE | `/youtube/ideas/{id}` | edita título, tema, nicho, observações, status, canal de destino e favorito / exclui |
| GET | `/youtube/ideas/{id}/analysis/quote` | custo da análise e saldo |
| POST | `/youtube/ideas/{id}/analyze` | job `yt_idea_analysis` (Idempotency-Key), cobrado da carteira; o resultado fica em `reference.analysis` |
| GET | `/youtube/templates/catalog` | 18 estilos de edição, etapas do roteiro e valores padrão do molde |
| GET/POST | `/youtube/templates` | lista (filtro `channel_id`) / cria molde: `settings`, `script_structure`, `identity`, `channel_ids` (validados no backend) |
| GET/PATCH/DELETE | `/youtube/templates/{id}` | detalhe / edição / exclusão (remove associações e padrões dos canais) |
| POST | `/youtube/templates/{id}/duplicate` | duplica o molde e suas associações |
| POST | `/youtube/templates/{id}/default` | `{channel_id?}`: padrão geral ou padrão de um canal |
| PUT | `/youtube/templates/{id}/channels` | substitui os canais associados (apenas canais do próprio usuário) |
| POST | `/youtube/templates/assets?slot=logo\|watermark` | upload de imagem de identidade (PNG/JPG/WEBP até 5 MB, reprocessada) |
| GET | `/youtube/styles` | biblioteca com 18 estilos (configuração completa de produção) + estilos personalizados do usuário e custo da análise |
| GET/POST | `/youtube/productions` | lista / cria produção (`mode` automatic\|assisted\|custom, canal, molde, estilo, ideia/tema, duração, idioma, voz, parâmetros); o briefing fica congelado no projeto |
| GET | `/youtube/productions/estimate?duration_seconds=` | custo estimado por etapa (roteiro, imagens, narração, render, thumbnail, metadados) |
| GET/DELETE | `/youtube/productions/{id}` | detalhe completo (cenas, render, thumbnails, metadados, SEO, capítulos, job em andamento) / excluir |
| GET | `/youtube/productions/{id}/quote?step=` | custo real da etapa (`auto`, `script`, `tool`, `produce`, `scene_image`, `thumbnail`, `metadata`) e saldo; `produce` cobra só cenas pendentes |
| POST | `/youtube/productions/{id}/auto` | modo automático: roteiro, cenas, narração, imagens, montagem, thumbnail e metadados (Idempotency-Key) |
| POST/PUT | `/youtube/productions/{id}/script` | job `yt_script` / salvar edição manual |
| POST | `/youtube/productions/{id}/script/tool` | `{action, instruction}` ferramentas de roteiro (`PRICE_YT_SCRIPT_TOOL`) |
| POST | `/youtube/productions/{id}/approve` | `{step}` aprovação no modo assistido (obrigatória antes de produzir) |
| POST / PUT | `/youtube/productions/{id}/scenes` / `scenes/order` | adicionar cena / reordenar |
| PATCH/DELETE | `/youtube/productions/{id}/scenes/{sid}` | editar (marca só a cena como pendente) / excluir |
| POST | `/youtube/productions/{id}/scenes/{sid}/duplicate\|media\|regenerate` | duplicar / substituir mídia (upload) / regenerar imagem da cena (job cobrado) |
| PATCH / POST | `/youtube/productions/{id}/audio` / `music` / `voice-preview` | voz, velocidade, idioma, volume e fades da trilha / enviar trilha (própria ou licenciada) / prévia da voz |
| PATCH / POST | `/youtube/productions/{id}/export` / `produce` | MP4, formato 16:9\|9:16\|1:1, resolução, fps, qualidade / job `yt_produce` (render FFmpeg no servidor) |
| POST | `/youtube/productions/{id}/thumbnails/generate\|from-scene/{sid}\|upload` | variações por IA (1–4) / quadro de cena / imagem própria (1280×720, até 2 MB) |
| PATCH / POST | `/youtube/productions/{id}/thumbnails/{tid}` / `{tid}/select` | editar texto, fonte, cores, contorno, sombra, posição, logo e recorte / definir favorita |
| POST/PATCH | `/youtube/productions/{id}/metadata` | job `yt_metadata` (títulos, descrição com capítulos, hashtags, tags) / editar; inclui indicador de SEO sem promessa de alcance |
| GET | `/youtube/publications?view=queue\|history\|all&status=` | fila/histórico do usuário, cota de envios do dia e disponibilidade do Google |
| POST | `/youtube/publications` | `{project_id}`: adiciona o vídeo produzido à fila como rascunho (metadados e thumbnail da produção) |
| GET/PATCH/DELETE | `/youtube/publications/{id}` | detalhe / editar título, descrição, tags, canal, visibilidade, agendamento, thumbnail e opções (volta a rascunho) / remover |
| POST | `/youtube/publications/{id}/review` | valida canal, permissão youtube.upload, vídeo real, título, descrição e declaração "feito para crianças"; retorna `fingerprint` |
| POST | `/youtube/publications/{id}/confirm` | `{fingerprint, when: now\|schedule}`: confirmação explícita; único caminho que libera o envio |
| POST | `/youtube/publications/{id}/cancel` / `retry` | cancelar (inclusive agendamento e envio em andamento) / reprocessar falha (retoma a sessão de upload) |
| GET | `/youtube/publications/{id}/history` | histórico imutável de ações e tentativas |
| POST | `/youtube/publications/authorize-upload` | `{channel_id?}`: autorização incremental do escopo youtube.upload no Google |
| GET | `/youtube/analytics?channel_id&period=7\|28\|90\|365\|custom&start&end` | indicadores, séries diárias, desempenho por semana/mês, vídeos, histórico de publicações, origem dos dados e métricas indisponíveis (somente YouTube Analytics/Data API; nada estimado) |
| GET | `/youtube/analytics/videos/{video_id}?channel_id&period` | detalhe ao vivo do vídeo: visualizações por dia e curva de retenção, quando disponível |
| POST | `/youtube/analytics/sync` | `{channel_id}`: sincronização manual (1 a cada 10 min por canal) |
| POST | `/youtube/analytics/authorize` | `{channel_id?, revenue}`: autorização incremental de yt-analytics.readonly (+ yt-analytics-monetary.readonly se `revenue`) |
| GET | `/youtube/batches` | lotes do usuário com contagens e progresso geral |
| POST | `/youtube/batches/parse` | `{text}`: normaliza uma lista importada (uma ideia por linha, numeração removida, máx. 50) |
| POST | `/youtube/batches` | `{name, channel_id?, config, themes[], idea_ids[], import_text?}`: cria lote em rascunho |
| GET/PATCH/DELETE | `/youtube/batches/{id}` | detalhe com itens e orçamento; PATCH altera nome/canal/config só em rascunho ou pausado; DELETE bloqueado com vídeo em produção |
| POST | `/youtube/batches/{id}/items` | adiciona ideias; DELETE `/items/{item_id}` remove item não iniciado ou com falha |
| PUT | `/youtube/batches/{id}/order` | `{ids}`: nova ordem completa dos itens |
| GET | `/youtube/batches/{id}/quote` | custo por vídeo, pendentes, total previsto, saldo, `sufficient` e `affordable` (calculado no servidor) |
| POST | `/youtube/batches/{id}/start` | `{strategy: all\|partial}`: `all` exige saldo para todos os pendentes (402); `partial` produz na ordem enquanto houver saldo |
| POST | `/youtube/productions/{id}/clips` | cria (ou reabre) um projeto de Criar Clipes com o vídeo final, sem novo upload e sem cobrança; só o processamento dos cortes consome créditos |
| POST | `/youtube/batches/{id}/pause` \| `/cancel` \| `/retry` | pausa (o vídeo atual termina), cancela pendentes, devolve à fila itens com falha/sem saldo (`{item_id?}`) |
| POST | `/youtube/styles/custom` | multipart `files` (1 vídeo ou 1–6 imagens), `name`, `notes`: guarda quadros da referência e paleta medida; status `pending` |
| GET/PATCH/DELETE | `/youtube/styles/custom/{id}` | detalhe / renomear e ajustar `config` (validada) / excluir (remove dos moldes) |
| GET | `/youtube/styles/custom/{id}/analysis/quote` | custo da análise e saldo |
| POST | `/youtube/styles/custom/{id}/analyze` | job `yt_style_analysis` (Idempotency-Key), cobrado da carteira (`PRICE_YT_STYLE_ANALYSIS`), reembolso em falha técnica |
| POST | `/youtube/styles/{key}/apply` | `{template_id, merge}`: aplica estilo embutido ou `custom:<id>` a um molde |

## Banco de dados (migrations)
`cd backend && alembic upgrade head` — usa `DATABASE_URL`. Nova alteração de modelo: `alembic revision --autogenerate -m "descrição"`. No PostgreSQL a migração inicial cria trigger que impede UPDATE/DELETE em `credit_transactions`.

### Bate-papo (`/chat`) — autenticado, nunca consome créditos
| Método | Rota | Descrição |
|---|---|---|
| GET | `/chat/config` | emojis permitidos, ícones de sala, limites |
| GET | `/chat/rooms` | salas com `member_count`, `online_count` (presença real), `unread_count`, `can_post` (6 salas iniciais criadas automaticamente) |
| POST/PATCH/DELETE | `/chat/rooms[/{id}]` | **admin**: criar, editar (nome, descrição, ícone, `access: public\|readonly`, `is_archived`), remover (soft). Auditado |
| GET | `/chat/rooms/{id}/messages?before=<msg_id>&limit≤100` | histórico paginado por cursor (mais antigas primeiro na página) → `{items, has_more}` |
| POST | `/chat/rooms/{id}/messages` | `{body, reply_to_id?, attachment_ids?}`. Pré-visualização de link gerada em segundo plano |
| POST | `/chat/rooms/{id}/read` | marca como lida (zera não lidas) |
| GET | `/chat/rooms/{id}/online` | perfis com conexão ativa na sala |
| POST | `/chat/rooms/{id}/attachments` | multipart `file` → anexo pendente (imagem JPG/PNG/WEBP/GIF ou vídeo MP4/WEBM) |
| PATCH/DELETE | `/chat/messages/{id}` | editar (autor, marca "editada") / excluir (autor ou admin; soft delete, conteúdo retido p/ moderação) |
| POST | `/chat/messages/{id}/reactions` | `{emoji}` alterna reação (somente emojis permitidos) |
| POST | `/chat/messages/{id}/report` | `{reason, details?}` (1 por usuário/mensagem) |
| GET / POST / DELETE | `/chat/blocks[/{user_id}]` | bloqueio de usuários (mensagens ocultadas e fora das não lidas) |

**WebSocket** `ws(s)://<api>/api/v1/chat/ws` — autenticado pelo cookie `access_token` (ou `Authorization: Bearer`); `Origin` precisa estar em `CORS_ORIGINS`.
Cliente → `{"type":"subscribe"|"unsubscribe","room_id"}`, `{"type":"ping","t"}` (a cada 25 s), `{"type":"typing","room_id"}`.
Servidor → `ready`, `subscribed`, `pong`, `message.created|updated|deleted`, `reaction.updated` (payload completo da mensagem), `presence {online_count, online_ids}`, `typing`, `room.activity` / `room.updated` (globais).
Envio de mensagens é sempre via REST (persistência + validação); o WebSocket só distribui eventos.
Com Redis (`REDIS_URL`) os eventos usam pub/sub e a presença usa sorted sets — funciona com várias instâncias. Sem Redis cai para memória (apenas um processo; dev).
Presença: usuário só aparece online com conexão ativa e heartbeat nos últimos `CHAT_PRESENCE_TTL_SECONDS`.

**Segurança/limites (env):** `CHAT_MESSAGES_PER_MINUTE`, `CHAT_MAX_MESSAGE_CHARS`, `CHAT_MAX_LINKS_PER_MESSAGE`, `CHAT_DUPLICATE_WINDOW_SECONDS` (bloqueia mensagem repetida), `CHAT_UPLOADS_PER_MINUTE`, `CHAT_MAX_IMAGE_MB`, `CHAT_MAX_VIDEO_MB`, `CHAT_MAX_ATTACHMENTS`, `CHAT_LINK_PREVIEW_ENABLED`.
Anexos validados pelo conteúdo (não pela extensão); imagens são decodificadas e regravadas (remove EXIF e payloads embutidos). A pré-visualização de links só acessa hosts públicos (bloqueia IPs privados/loopback, revalida a cada redirect, timeout 3 s, máx. 512 KB) — proteção contra SSRF.
Retenção: mensagens excluídas ficam no banco (soft delete) para análise de denúncias.
