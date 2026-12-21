# Sistema financeiro: créditos, preços, custos e pagamentos

Referência técnica do dinheiro dentro do CLIPIA. Valores são os **padrões do código** (`backend/app/core/config.py`) no commit-base `b8af120`; o admin pode alterá-los em `/admin/precos` (tabela `app_settings`). Todos os preços em créditos estão marcados no código como **provisórios**.

## 1. Carteira de créditos

| Tabela | Função |
|---|---|
| `credit_wallets` | `balance` (disponível) e `reserved` (reservado); CHECK ≥ 0 |
| `credit_transactions` | Extrato imutável (trigger no PostgreSQL impede UPDATE/DELETE); `idempotency_key` única; `balance_after`, `reserved_after`; vínculos com job, pagamento, reserva e admin; `is_test` |
| `credit_reservations` | Uma por job (`job_id` único): `reserved` → `confirmed` / `released` / `refunded`; `allocations` por lote |
| `credit_lots` | Origem (`welcome`, `subscription`, `addon`, `admin`, `refund`, `legacy`), `remaining`, `expires_at`; soma dos restantes = saldo |

Código: `backend/app/services/credits.py`, `backend/app/models.py`; migrations 0001, 0014, 0018.

## 2. Reserva, consumo e reembolso

1. **Reserva** — `jobs.create_job` cria o job e reserva na mesma transação, com atualização condicional (`balance >= valor`); sem saldo → HTTP 402 `insufficient_credits` (`{required, balance}`). Lotes consumidos do que vence antes para os sem validade.
2. **Captura** — no sucesso, `credits.capture(final_amount)`: nunca acima do reservado; a diferença volta como liberação. `final_credits` vem do handler (ex.: AI Clips cobra pelos cortes realmente gerados) ou do modo variável (`cost_engine.final_credits`).
3. **Reembolso** — `credits.refund`, 100%, idempotente (`job:{id}:refund`).

| Causa da falha | Resultado |
|---|---|
| `TechnicalError`, `ProviderError`, `RenderError`, `StorageError`, `ProviderNotConfigured` no meio do job, tempo esgotado, erro inesperado, worker órfão | **Reembolso integral** + `discard_outputs` (apaga saídas do job e restaura cenas) |
| `UserInputError` | Cobrado (`refund_status = denied`) |
| Resultado após encerramento | Descartado (`late_result`) |
| Admin | `POST /admin/jobs/{id}/refund` só para falha técnica |

## 3. Idempotência

| Ponto | Mecanismo |
|---|---|
| Rotas pagas | Header `Idempotency-Key` (≤100); (usuário, chave) único em `generation_jobs` e `payments` |
| Execução de job | Claim condicional `queued → running` |
| Concorrência por projeto | `assert_project_idle` com `SELECT … FOR UPDATE` → 409 `project_busy` |
| Créditos de pagamento | Chaves `payment:{id}:credit`, `:cycle:k`, `:chargeback`, `:regrant:n`; `cycle_key` único em lotes de assinatura |
| Webhooks | `webhook_events` com (provedor, id do evento) único |
| Upgrade de plano | Um pendente por assinatura; `subscription_changes.payment_id` único |

## 4. Preços em créditos

| Área | Chave | Padrão |
|---|---|---|
| Vídeo 3D (modo tabela) | `PRICE_STORY_30S` / `60S` / `120S` / `300S` | 18 / 30 / 55 / 125 |
| Animação por IA (3D e YouTube) | `PRICE_ANIMATION_PER_SECOND` | 6 por segundo animado (2–10 s por cena, arredondado para cima) |
| Roteiros grátis do 3D | `FREE_SCRIPT_GENERATIONS_PER_PROJECT` | 5 por projeto |
| Edições do 3D | `PRICE_SCENE_CHANGE` / `PRICE_TEXT_EDIT` / `PRICE_CAPTION_EDIT` / `PRICE_MUSIC_EDIT` | 5 / 0 / 0 / 0 |
| AI Clips | `PRICE_CLIPS_PER_SOURCE_MINUTE`, `PRICE_CLIPS_MINIMUM`, `PRICE_CLIPS_PER_CUT`, `PRICE_CLIPS_CAPTIONS_PER_MINUTE`, `PRICE_CLIPS_RESIZE_PER_CUT`, `PRICE_CLIP_RERENDER_TRIM`, `PRICE_CLIPS_CUSTOM_CAPTIONS` | 2, 0, 2, 1, 1, 1, 2 |
| Legendas (só orçamento da AI Video Factory, planejada) | `PRICE_SUBTITLES_PER_MINUTE`, `PRICE_SUBTITLE_TRANSLATION_PER_MINUTE` | 1, 1 |
| Estúdio YouTube | `PRICE_YT_SCRIPT`, `_SCRIPT_TOOL`, `_IDEA_ANALYSIS`, `_STYLE_ANALYSIS`, `_VOICE_PER_MINUTE`, `_IMAGE_SCENE`, `_RENDER_PER_MINUTE`, `_THUMBNAIL`, `_METADATA` | 10, 2, 5, 8, 2, 4, 5, 4, 3 |
| Cena "vídeo" do YouTube | imagem + animação | 4 + 6 × segundos (ex.: 8 s = 52) |
| Legado sem uso | `PRICE_YT_VIDEO_SCENE` | 30 — substituído no commit `b8af120`; fora de `pricing.EDITABLE` |

Detalhes do orçamento do AI Clips em `services/pricing.py:clips_breakdown` (reserva o pior caso; cobra pelos cortes gerados). Preços exibidos ao usuário vêm de `GET /credits/pricing` e dos endpoints `/quote` — o frontend nunca calcula preço.

**Modo variável do Vídeo 3D** (`cost_engine.story_estimate`): créditos = `ceil(custo estimado ÷ (receita por crédito × (1 − TARGET_MARGIN_PERCENT)))`, reservando o máximo e devolvendo a diferença pelo custo real. Só funciona se o admin cadastrar `MODEL_COSTS`/`STORY_COST_MODEL`; caso contrário vale o modo tabela. O adicional de animação é sempre por segundo (fora do acerto variável).

## 5. Planos e pacotes

| Plano | Mensal | Anual (15% off) | Créditos/mês |
|---|---|---|---|
| Gratuito | R$ 0 | — | 0 (30 de boas-vindas, após confirmar e-mail) |
| Creator | R$ 29,90 | R$ 304,98 | 120 |
| Pro (recomendado) | R$ 59,90 | R$ 610,98 | 300 |
| Studio | R$ 119,90 | R$ 1.222,98 | 700 |
| Agency | R$ 249,90 | R$ 2.548,98 | 1.600 |

| Pacote (exige assinatura ativa ou em atraso) | Créditos | Preço |
|---|---|---|
| Pequeno | 100 | R$ 24,90 |
| Médio | 250 | R$ 54,90 |
| Grande | 600 | R$ 119,90 |
| Premium | 1.500 | R$ 249,90 |

- Créditos de assinatura acumulam; no anual são liberados 1/12 por mês (`subscriptions.grant_due` via `credits.lots_tick`).
- Validades (`WELCOME_CREDITS_VALID_DAYS`, `ADDON_CREDITS_VALID_DAYS`, `SUBSCRIPTION_CREDITS_EXPIRE_DAYS_AFTER_END`) = 0 → não expiram.
- Upgrade: cobrança avulsa proporcional (mínimo `UPGRADE_MIN_CHARGE_CENTS` = R$ 5,00), créditos proporcionais após pagamento. Downgrade: na próxima cobrança. Cancelamento: plano vale até o fim do período. Tolerância de atraso: `SUBSCRIPTION_GRACE_DAYS` = 3.
- **Permissões por plano desligadas** (`PLAN_ACCESS_ENFORCED=0`) e planos padrão tratados como "legado com acesso total": hoje os planos diferem só em preço e créditos. Benefícios marcados como `pending` em `PLANS_JSON` não estão implementados.
- Alertas de saldo (`services/credit_alerts.py`): 20%, 10% e 0% dos créditos mensais, uma vez por ciclo, só assinantes.

## 6. Custos dos provedores e conversão de moeda

- Cada `ProviderResult.cost_cents` (centavos de **real**) é somado em `generation_jobs.provider_cost_cents` por `jobs.add_cost` (arredonda para cima). Tokens de LLM são precificados pela tabela `MODEL_COSTS` do admin.
- Fornecedores cobrados em dólar convertem com `USD_BRL_RATE` (padrão **0** → custo registrado 0; obrigatório em produção quando Deepgram, Polly, Gemini ou Runway estão ativos).
- Tarifas de referência no código (não conferidas com faturas reais): Deepgram US$ 0,0043/min; Polly US$ 16 / milhão de caracteres; Gemini US$ 1,50 / 7,50 / 30 por milhão de tokens (entrada / texto / imagem); Runway 5 créditos Runway por segundo × US$ 0,01.
- O custo pago ao fornecedor fica registrado mesmo quando o usuário é reembolsado (`_reload_keeping_cost`), inclusive recusas cobradas pela Runway.
- **Receita por crédito** para margem: menor valor entre planos e pacotes (`cost_engine.revenue_per_credit_cents`; padrão ≈ R$ 0,133, Agency anual) ou `REVENUE_PER_CREDIT_OVERRIDE_MILLICENTS`.
- **Relatórios:** `GET /admin/finance` (receita aprovada, estornos, créditos emitidos/consumidos/reembolsados; ignora `is_test`) e `GET /admin/costs` (custo do provedor × créditos por tipo de job, meta de margem `TARGET_MARGIN_PERCENT` = 60%).

## 7. Pagamentos (Asaas)

Fluxo de um pacote:

```mermaid
sequenceDiagram
    participant U as Usuário
    participant API as API CLIPIA
    participant A as Asaas
    U->>API: POST /payments/checkout {package_id, method} + Idempotency-Key
    API->>A: cria/obtém cliente (CPF/CNPJ) e cobrança (externalReference)
    API-->>U: PaymentOut (QR Pix ou link de boleto/cartão)
    U->>A: paga
    A->>API: POST /payments/webhook/asaas (asaas-access-token)
    API->>API: dedupe do evento
    API->>A: GET status da cobrança (fonte da verdade)
    API->>API: valor confere? → credita uma única vez (lote addon)
    Note over API: Reconciliação a cada 30 min cobre webhooks perdidos
```

- Créditos **somente** após confirmação válida do gateway — voltar à página de sucesso não libera nada.
- Valor divergente → `amount_mismatch` auditado, sem créditos.
- Estorno/chargeback → retira os créditos daquele pagamento; déficit registrado se o saldo não cobrir (`chargeback_shortfall`); estorno negado/disputa revertida devolve.
- Duplicidade comprovada → estorno automático (`ASAAS_AUTO_REFUND`); boleto ou falha → fila manual (`/admin/reconciliation/manual`).
- Recuperação de resposta perdida (busca pela referência do CLIPIA), eventos fora de ordem e assinaturas órfãs tratados (`services/payments.py`, `services/subscriptions.py`).
- Ambientes: sandbox (padrão) e produção (exige `ASAAS_ENV=production`, URL `https://api.asaas.com/v3` e `ASAAS_ALLOW_PRODUCTION=true`). Rotas `mock-approve`/`mock-charge` respondem 404 em produção; no Sandbox usam a confirmação oficial do Sandbox.
- Estado: código completo e testado com API simulada; **homologação no Sandbox real não confirmada**.

## 8. Reconciliação

| Rotina | O que faz |
|---|---|
| `payments.reconcile` (30 min, fila `billing`) | Reconsulta pagamentos e assinaturas pendentes/incertos; backoff 30 min → 24 h; após 8 tentativas, revisão manual |
| `billing.heartbeat` (5 min) | Sinal de vida do worker de cobrança, exibido em `/admin/monitoring/billing` e `/health/ready` |
| `billing_runs` | Registro de cada rodada da reconciliação |
| `subscriptions.expire` (1 h) | Encerra assinaturas canceladas cujo período terminou |
