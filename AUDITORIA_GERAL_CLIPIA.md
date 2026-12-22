# AUDITORIA GERAL — CLIPIA (Etapa 1)

**Data:** 14/12/2026. **Branch:** `master`, commit `a070e3a`, igual a `origin/master`, sem alterações locais.

**Escopo:** só leitura. Nenhum código, preço, crédito, plano, banco, migração, configuração do Asaas ou de provedor foi alterado. Não houve chamada a API externa e nenhum `.env` foi lido.

**Legenda de status:**
- **TESTADO** = implementado e testado.
- **NÃO VALIDADO** = implementado, mas não validado.
- **PARCIAL** = parcialmente implementado.
- **AUSENTE** = não implementado.
- **ERRO** = com erro.
- **EXTERNO** = depende de serviço externo.
- **DECISÃO** = depende de decisão do proprietário.

---

## A. O que foi analisado

- **Backend.** Em `backend/app`:
  - `api/`: 11 arquivos de rotas.
  - `services/`: créditos, pagamentos, assinaturas, preços, permissões, jobs, clips, stories, Estúdio YouTube, alertas, manutenção e notificações.
  - `providers/`: Asaas, pagamento, LLM, mídia de IA, importação e storage.
  - `models.py`, `schemas.py`, `core/` (config, segurança, rate limit, banco), `workers/` (Celery) e `media/ffmpeg.py`.
  - `alembic/versions/`, com as migrações 0001 a 0016.
  - `tests/`, com 28 arquivos de teste.
- **Frontend.** Em `frontend/`: `app/` (área logada, autenticação, admin, páginas públicas), `components/`, `hooks/`, `lib/`, configuração do vitest e do eslint.
- **Infraestrutura.** `docker-compose.yml`, os dois Dockerfiles, os `.env.example`, `docs/API.md`, `docs/DEPLOY.md` e os `.gitignore`.
- **Git.** Lista de arquivos versionados, arquivos ignorados e busca de padrões de segredo, inclusive no histórico.

### Verificações executadas

| Comando | Resultado real |
|---|---|
| `pytest -q` (backend) | 239 testes: 238 passaram, 1 pulado, 0 falhas |
| `alembic heads` | `0016 (head)`: só uma cabeça |
| `npx tsc --noEmit` | 0 erros |
| `npx eslint .` | 0 erros, 5 avisos (já existiam) |
| `npx vitest run` | **Nenhum arquivo de teste.** A pasta `frontend/__tests__/` está vazia |
| PostgreSQL, Redis, FFmpeg e Docker locais | **Não instalados nesta máquina.** Concorrência real, filas e renderização não puderam ser validadas |

Todos os testes do backend usam SQLite, provedores mock, `FFMPEG_DISABLED` e rede bloqueada (`backend/tests/conftest.py`).

---

## 1. Arquitetura atual

```
Navegador ── Next.js 16 (frontend, só NEXT_PUBLIC_*) ── cookie HttpOnly ──► FastAPI (/api/v1)
                                                                              │
                         ┌───────────────────────┬──────────────────────────┼──────────────────────┐
                    PostgreSQL 16           Redis 7 (fila,          Celery worker + beat       Storage local (HMAC)
                 (SQLite em dev/teste)    rate limit, pub/sub)     (jobs, manutenção)          ou Cloudflare R2
                                                                              │
                       Provedores: Anthropic (LLM, real) · yt-dlp (real) · imagem/voz/animação/transcrição (só mock)
                       Pagamentos: Asaas (Sandbox) · Mercado Pago (legado) · mock
                       Google OAuth (canal YouTube) · SMTP (verificação de e-mail)
```

- **Créditos.** Lotes por origem, consumidos pelo vencimento mais próximo. O fluxo é reserva, captura e reembolso, com extrato imutável e chaves de idempotência.
- **Jobs.** O job é criado junto com a reserva. O worker assume o job de forma condicional (queued para running). No sucesso os créditos são capturados; em falha técnica, reembolsados.
- **Permissões.** Ficam em `services/entitlements.py`, com ferramentas por plano. A verificação está em `create_job` e em `require_tool()`. Hoje está **desligada por padrão** (`PLAN_ACCESS_ENFORCED=0`).

## 2. Estrutura de pastas

```
backend/app/{api,core,services,providers,workers,media}, models.py, schemas.py, main.py
backend/alembic/versions/ (0001–0016)   backend/tests/ (28 arquivos)
frontend/{app,components,hooks,lib,public}   frontend/__tests__/ (vazia)
docs/{API.md,DEPLOY.md}   docker-compose.yml
```

## 3. Tecnologias

| Camada | Tecnologias |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, pydantic-settings, Celery, Redis, bcrypt, JWT, Fernet, FFmpeg (subprocess), PIL, yt-dlp, SDK Anthropic, boto3 (R2) |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind 4, React Query, zod, Vitest (configurado, sem testes), ESLint |
| Infra | Docker, docker-compose (db, redis, migrate, api, worker, beat, frontend) |

## 4. Funcionalidades existentes (com evidência)

| Área | Status | Evidência |
|---|---|---|
| Cadastro, login e hash bcrypt | TESTADO | `api/auth.py`; testes `test_register_login_me`, `test_login_wrong_password_and_unauthenticated` |
| Verificação de e-mail por SMTP | TESTADO / EXTERNO | `services/mailer.py`; teste `test_email_verification_releases_bonus_once` |
| Isolamento entre usuários (IDOR) | TESTADO | `test_user_cannot_access_other_users_data`, `test_isolation_between_users` |
| Rotas de admin protegidas | TESTADO | `test_admin_routes_require_admin` |
| Carteira: lotes, vencimento, reserva, captura, reembolso e idempotência | TESTADO (em SQLite) | `services/credits.py`; `test_reserve_capture_refund_idempotent`, `test_concurrent_reservations_of_same_balance`, `test_consumption_order_expiring_first_and_no_negative_balance` |
| Extrato imutável | TESTADO (ORM). A trigger do Postgres não é testada | `models.py:119-126`, migração 0001 |
| Orçamento igual à cobrança | TESTADO | `test_youtube_quote_equals_charge_and_retry_never_charges_twice`, `test_clips_minimum_in_quote_and_charge` |
| Reembolso em falha técnica | TESTADO | `test_technical_failure_after_reservation_refunds` |
| Alertas de 20%, 10% e 0% com deduplicação | TESTADO | `test_credit_alerts.py` (5 testes) |
| Asaas: compra avulsa (Pix, boleto, cartão) e webhook creditando uma vez | TESTADO (Sandbox simulado) | `test_addon_pix_checkout_customer_once_and_webhook_credits_once` |
| Asaas: assinatura mensal e anual, troca e cancelamento | TESTADO (simulado) | `test_monthly_and_annual_subscriptions_change_and_cancel` |
| Webhook: token próprio, nova consulta ao Asaas, registro de eventos e erro 503 em falha temporária | TESTADO | `payments.py:314-387`; `test_asaas.py` |
| Separação entre Sandbox e produção e bloqueio de chaves misturadas | TESTADO | `test_config_guards`, `test_isolation_mixed_environments_fail_safe` |
| Testes isolados da API real do Asaas | TESTADO | `test_isolation_real_asaas_api_is_blocked_without_mock` |
| Upgrade proporcional, downgrade agendado e tolerância de 3 dias | TESTADO | `test_plan_access.py` (26 testes) |
| Bloqueio para excluir plano com assinantes | TESTADO | `test_admin_cannot_remove_plan_with_subscribers` |
| Publicação no YouTube só com confirmação explícita | TESTADO | `test_never_uploads_without_explicit_confirmation` |
| Produção em lote no Estúdio | TESTADO (mock) | `test_one_failure_does_not_stop_others_and_retry` |
| Validações de segurança ao iniciar em produção | TESTADO | `config.py:214-239`; `test_config_guards` |
| Headers de segurança, CORS restrito e erro 500 genérico | TESTADO | `main.py`; `test_unhandled_error_is_generic_with_request_id` |
| Telas do frontend (todas as áreas, admin com 14 telas) | NÃO VALIDADO | Nenhum teste automatizado de frontend |
| Checkout no frontend: só consulta o backend, não libera créditos | NÃO VALIDADO (código correto) | `hooks/use-credits.ts:107-114` |

## 5. Funcionalidades incompletas

| Item | Status | Detalhe |
|---|---|---|
| **Provedores de imagem, animação, voz (TTS) e transcrição** | AUSENTE | `providers/media_ai.py` tem só mock ou `No*`. Em produção, AI Clips (precisa de transcrição), a geração do Vídeo 3D e a produção do Estúdio YouTube respondem 503 |
| LLM Anthropic (roteiros e ferramentas de texto) | EXTERNO / NÃO VALIDADO | É a única IA real (`providers/llm.py:221-335`) e nunca foi testada contra a API real |
| Importação por link (yt-dlp e Twitch) | EXTERNO / NÃO VALIDADO | Integração real, mas o yt-dlp não está instalado no `.venv` local |
| Renderização FFmpeg (cortes, 3D, YouTube) | NÃO VALIDADO | Todos os testes rodam com `FFMPEG_DISABLED` |
| Storage R2 | NÃO VALIDADO | Sem timeout ou retry configurados |
| **AI Video Factory** | AUSENTE (só orçamento) | Só existem `POST /credits/factory-quote` e a tela "Em breve". Não há rotas, jobs ou modelos |
| Legendas e tradução no Estúdio | PARCIAL | Legenda só queimada no vídeo; sem exportar SRT; tradução de legenda marcada como indisponível |
| **E-mail de redefinição de senha** | ERRO | O token é gerado, mas **nenhum e-mail é enviado**; em dev o link só vai para o log (`api/auth.py:184-187`) |
| Cancelamento de job pelo usuário | AUSENTE | Só existe cancelamento de lote e de publicação |
| Reconciliação periódica com o Asaas | AUSENTE | Nenhuma tarefa no beat; o status `needs_reconciliation` não é tratado por nenhuma rotina |
| Estorno ao cliente de upgrade pago e não aplicado | PARCIAL | Gera só auditoria, sem estorno automático (`subscriptions.py:617-625`) |
| Mercado Pago (legado) | NÃO VALIDADO | Webhook ativo, mas sem registro de eventos; só a assinatura HMAC é testada |
| Testes de frontend | AUSENTE | `frontend/__tests__/` vazia |
| Monitoramento de erros (Sentry ou similar) e backups | AUSENTE | Nada no código; o `DEPLOY.md` só recomenda `pg_dump` |
| Documentação do Asaas | AUSENTE | `docs/DEPLOY.md` e `docs/API.md` não mencionam o Asaas; não há README na raiz |
| Bloqueio por plano antes do formulário | PARCIAL | Só o cadeado no menu; o erro `plan_required` só aparece ao enviar |

## 6. Erros identificados

| # | Severidade | Erro | Local |
|---|---|---|---|
| E1 | **Alto** | **Resposta perdida depois de o Asaas criar a cobrança.** Qualquer exceção (inclusive timeout) marca `create_failed`, e a nova tentativa com a mesma chave cria **outra cobrança** no Asaas. O POST não tem idempotência e não há busca por `externalReference`. Conferido no código. | `services/payments.py:158-166`, `129-131` |
| E2 | **Alto** | Mesmo problema em `subscriptions.start`: pode sobrar uma assinatura órfã no Asaas, que continua cobrando. | `services/subscriptions.py:107-134` |
| E3 | **Alto** | O reset de senha não envia e-mail (conferido no código). | `api/auth.py:184-187` |
| E4 | **Médio** | Job concluído depois do timeout: o reaper falha o job e reembolsa; quando o handler termina, `capture` retorna False (ignorado) e o job vira `succeeded`, entregando o conteúdo **de graça** (conferido). Também não há `time_limit` no Celery. | `services/jobs.py:284-296`, `369-373`; `workers/celery_app.py` |
| E5 | **Médio** | Erros de domínio (`Conflict`, `NotFound`, `InsufficientCredits`) lançados no meio do job são tratados como falha do usuário e **capturados por inteiro**. | `services/jobs.py:310-315`; `core/errors.py` |
| E6 | **Médio** | Status `REFUND_REQUESTED` e `AWAITING_CHARGEBACK_REVERSAL` são tratados como estornado. Os créditos são removidos e não há transição de volta se o Asaas confirmar o recebimento. | `providers/asaas.py:28-29`; `payments.py:216` |
| E7 | **Médio** | Chargeback de cobrança de assinatura remove créditos, mas a assinatura segue ativa com o período estendido. | `payments.py:237-241` |
| E8 | **Médio** | O wizard 3D cria o projeto antes do roteiro; uma tentativa negada deixa um projeto vazio. | `frontend/components/stories/story-wizard.tsx:67-69` |
| E9 | **Médio** | Abuso de custo: o roteiro 3D é gratuito, com limite de 5 **por projeto**, e criar projetos não tem limite. Isso permite chamadas ilimitadas ao Claude, limitadas só pelo rate limit por IP. | `services/stories.py:91`; `api/user_routes.py:399` |
| E10 | **Médio** | O custo real do 3D soma só as imagens (TTS e animação ficam de fora): devolveria créditos a mais quando houver provedores reais. | `services/stories.py:294`, `331`, `349` |
| E11 | **Médio** | Logout não invalida o JWT de 24 h (`token_version` não é incrementado). | `api/auth.py:159-164` |
| E12 | **Médio** | Assinar plano não abre diálogo de confirmação (valor e ciclo) e não envia Idempotency-Key em `useSubscribe` e `useUpgrade`. | `components/credits/subscription-panel.tsx:265-275`; `hooks/use-credits.ts:56-90` |
| E13 | Baixo | Lote vencido ainda pode ser gasto por até 1 h; reembolso para lote vencido cria lote **sem validade**. | `services/credits.py:107`, `142-150` |
| E14 | Baixo | O rate limit cai para memória de forma permanente se o Redis falhar uma vez; o dicionário em memória nunca é limpo. | `core/ratelimit.py:114-124` |
| E15 | Baixo | Upload de até 2 GB é gravado em disco antes de validar o tamanho. | `services/clips.py:71-84` |
| E16 | Baixo | Upload no frontend perde o corpo do erro (402 e `plan_required` sem detalhes); `window.open` após `await` pode ser bloqueado como popup. | `lib/api.ts:138`; `checkout-panel.tsx:163` |
| E17 | Baixo | Preços de pacotes fixos no frontend como fallback. | `lib/constants.ts:3-8` |
| E18 | Baixo | O FAQ cita só Pix e cartão (falta boleto); o saldo no erro 402 aparece sem formatação. | `lib/faq.ts:30`; `api-error.tsx:12` |
| E19 | Baixo | O orçamento não fica vinculado à confirmação: se o admin mudar o preço no meio, cobra-se o valor novo. | `services/jobs.py:55` |
| E20 | Baixo | Créditos de upgrade gravados como `subscription` reiniciam o "ciclo" dos alertas, que podem se repetir. | `services/subscriptions.py:603`, `630` |

## 7. Riscos financeiros

1. **Alto: cobrança duplicada ou assinatura órfã por resposta perdida (E1, E2).** Esse cenário real não tem teste; o teste existente cobre só falha antes de a cobrança existir.
2. **Alto: falta reconciliação periódica.** Renovação e aprovação dependem só de webhook. Um webhook perdido deixa o pagamento pendente e pode bloquear o assinante após a tolerância.
3. **Médio: conteúdo entregue sem cobrança** em job concluído após o timeout (E4).
4. **Médio: cobrança indevida** quando o job falha com erro de domínio (E5).
5. **Médio: mapeamento de estorno e chargeback** (E6, E7). Quando o usuário já gastou os créditos, o estorno parcial é só registrado na auditoria (decisão).
6. **Médio: o custo real do 3D vai subestimar** quando houver provedores reais (E10). Custo real acima do reservado é absorvido pela plataforma (decisão).
7. **Médio: permissões desligadas por padrão** e planos padrão (creator, pro, studio, agency) tratados como legados com acesso total. Na prática, ninguém é bloqueado hoje (decisão).
8. **Baixo:** validade de lotes (E13), alertas repetidos (E20), orçamento não vinculado (E19).
9. **Não validado:** concorrência em PostgreSQL. Toda a suíte roda em SQLite, onde `FOR UPDATE` não tem efeito.

## 8. Riscos de segurança

| Risco | Severidade |
|---|---|
| Reset de senha inoperante (E3): usuário sem recuperação de conta | Alto |
| Logout não revoga o token (E11) | Médio |
| Abuso de custo no LLM (E9) | Médio |
| Sem `time_limit` nos workers; um job travado ocupa o worker | Médio |
| Rate limit degradado por processo (E14) | Baixo |
| Upload grande gravado antes de validar (E15); sem limite de corpo no proxy | Baixo |
| Traceback salvo em `job.logs` (verificar se é exposto ao usuário) | Baixo |
| A mesma `SECRET_KEY` assina JWT, URLs e o state do OAuth | Baixo |
| docker-compose: senha padrão `clipia` no Postgres e porta 8000 da API exposta | Médio (só em produção) |
| Segredos no Git: **nenhum encontrado** (só chaves falsas nos testes). `.env.local` está ignorado e fora do Git | OK |
| Variáveis no frontend: só `NEXT_PUBLIC_API_URL` e `NEXT_PUBLIC_BRAND_NAME`; sessão em cookie HttpOnly | OK |

## 9. Dependências externas

| Serviço | Situação |
|---|---|
| Asaas | Integração pronta e testada com simulação; **homologação real no Sandbox pendente** (credenciais Sandbox e URL pública para o webhook) |
| Anthropic (LLM) | Integração real; falta credencial de produção e teste real |
| Provedores de imagem, voz, animação e transcrição | **Não escolhidos nem integrados** (decisão) |
| Google Cloud (OAuth, YouTube Data e Analytics) | Integração real; precisa de projeto e verificação do app OAuth junto ao Google |
| SMTP transacional | Usado na verificação de e-mail; falta usá-lo no reset de senha |
| Cloudflare R2 (ou storage local) | Código existe; não validado |
| PostgreSQL, Redis e FFmpeg | Necessários em produção; não validados localmente |
| Twitch (opcional) e yt-dlp | Reais; não validados |
| Monitoramento e backups | Inexistentes |

## 10. Pendências para lançamento

**Bloqueadoras:**
1. Integrar provedores reais de imagem, voz, animação e transcrição. Sem eles, as ferramentas principais não funcionam em produção.
2. Corrigir E1 e E2 (resposta perdida no Asaas) e criar a reconciliação periódica.
3. Implementar o e-mail de redefinição de senha (E3).
4. Corrigir E4 (job concluído após timeout) e E5 (cobrança em erro de domínio); configurar `time_limit` no Celery.
5. Decidir e ativar permissões (`PLAN_ACCESS_ENFORCED`) e os novos planos (Clips, 3D, YouTube, All Access).
6. Homologar o Asaas no Sandbox de ponta a ponta (Pix, boleto, cartão, renovação, recusa, estorno, webhooks).
7. Validar concorrência e migrações em PostgreSQL real.
8. Infraestrutura de produção: storage, workers, FFmpeg, backups, monitoramento e HTTPS.

**Importantes:** E6, E7, E9, E10, E11, E12; diálogo de confirmação ao assinar; testes de frontend nos fluxos críticos (auth, checkout, carteira); documentação do Asaas e README.

**Funcionalidade:** AI Video Factory (hoje só orçamento); exportar SRT e tradução de legendas no Estúdio.

## 11. Arquivos que precisarão ser modificados (previsão)

- **Pagamentos e reconciliação:**
  - `backend/app/services/payments.py`
  - `services/subscriptions.py`
  - `providers/asaas.py`
  - `services/maintenance.py`
  - `workers/celery_app.py`
  - novos testes em `tests/test_asaas.py`
- **Jobs:**
  - `services/jobs.py`
  - `core/errors.py`
  - `workers/celery_app.py`
- **Autenticação:**
  - `api/auth.py`
  - `services/mailer.py`
- **Créditos:** `services/credits.py` (E13), `services/credit_alerts.py` e `services/subscriptions.py` (E20).
- **Custos do 3D:** `services/stories.py`, `services/cost_engine.py`.
- **Provedores:** `providers/media_ai.py`, `providers/registry.py`, `core/config.py`, `.env.example`.
- **Planos:**
  - `core/config.py`
  - `services/pricing.py`
  - `services/entitlements.py`
  - migração nova, se houver novos campos
  - telas de planos e admin
- **Frontend:**
  - `components/credits/subscription-panel.tsx`
  - `hooks/use-credits.ts`
  - `components/stories/story-wizard.tsx`
  - `lib/api.ts`
  - `lib/constants.ts`
  - `lib/faq.ts`
  - `components/api-error.tsx`
  - novos testes em `frontend/__tests__/`
- **Infra e documentação:**
  - `docker-compose.yml`
  - `backend/app/core/db.py` (pool)
  - `docs/DEPLOY.md`
  - `docs/API.md`
  - README

## 12. Ordem recomendada de implementação

1. **Segurança financeira do Asaas** (Etapas 3 e 4): E1, E2, reconciliação periódica, E6, E7, com testes de resposta perdida e webhook perdido.
2. **Consistência dos jobs:** E4, E5, `time_limit`, E10 e E13.
3. **Autenticação:** e-mail de reset (E3), logout com revogação (E11), limite contra abuso do LLM (E9).
4. **Arquitetura de planos (Etapa 2):** definir os 4 planos, o acesso dos legados e do plano gratuito, ativar `PLAN_ACCESS_ENFORCED`; confirmação e idempotência na assinatura (E12).
5. **Provedores reais de IA (Etapa 5):** escolha com custos (decisão), integração, custo real no orçamento e validação com FFmpeg real.
6. **Homologação do Asaas no Sandbox** com credenciais de teste e webhook público.
7. **Infraestrutura (Etapa 8):** PostgreSQL, Redis, workers, storage, backups e monitoramento; testes de concorrência em PostgreSQL.
8. **Interface (Etapa 7)** e testes de frontend; documentação.
9. **AI Video Factory:** depois de os provedores existirem.
10. **Homologação final (Etapa 9)** com a matriz de cenários A a F.

---

## O que já está realmente pronto (testado)

- Carteira (em SQLite).
- Orçamento igual à cobrança.
- Reembolso em falha técnica.
- Alertas de 20%, 10% e 0%.
- Webhooks do Asaas: token, nova consulta e idempotência.
- Separação Sandbox/produção.
- Upgrade, downgrade e tolerância.
- Isolamento entre usuários.
- Proteção do admin.
- Confirmação antes de publicar no YouTube.
- Validações ao iniciar em produção.

Esses itens foram validados por testes automatizados com simulação, não por homologação real.

## Decisões pendentes do proprietário

1. Provedores de imagem, voz, animação e transcrição, e o orçamento de custo.
2. Ativar `PLAN_ACCESS_ENFORCED` e definir os 4 planos novos. Hoje os planos padrão contam como legados, com acesso total.
3. Política para estorno quando o usuário já gastou os créditos, e para custo real acima do reservado.
4. Escopo e prioridade da AI Video Factory.
5. Fornecedores de infraestrutura (hospedagem, banco, storage, monitoramento).
