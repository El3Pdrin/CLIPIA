# Guia: como integrar uma nova API ao CLIPIA

Este guia mostra, passo a passo, como plugar um novo serviço externo (IA, mídia, pagamento etc.) **seguindo os padrões que já existem no código**. Os exemplos vêm das integrações reais do projeto: Deepgram (`backend/app/providers/deepgram.py`), Runway (`providers/runway.py`), Gemini (`providers/gemini_image.py`), Polly (`providers/polly.py`) e Asaas (`providers/asaas.py`).

Antes, leia [ARQUITETURA.md](ARQUITETURA.md) (visão das peças) e [INTEGRACOES.md](INTEGRACOES.md) (como cada integração atual funciona).

> **Regras do projeto que valem para qualquer integração**
> - Chamadas a provedores acontecem **somente no backend**; nenhuma chave chega ao frontend.
> - Chaves ficam em variáveis de ambiente. **Nunca** em arquivo versionado, log ou mensagem de erro.
> - Usar apenas a API **documentada oficialmente** pelo fornecedor. Não inventar parâmetros nem capacidades.
> - Sem chave, o provedor fica "aguardando configuração" (`ProviderNotConfigured`) e **nada é cobrado**.
> - Mock é mock: identificado com `is_mock=True` e marcado como demonstração; nunca substitui a integração real nem conta como teste aprovado.
> - Testes **nunca** acessam a rede (bloqueio central em `backend/tests/conftest.py`); use `httpx.MockTransport`.
> - Falha técnica do provedor = **reembolso integral** ao usuário; o custo já pago ao fornecedor continua registrado.

---

## 1. Mapa: onde cada coisa fica

| O quê | Onde | Para que serve |
|---|---|---|
| Interface (contrato) de cada tipo de provedor | `backend/app/providers/base.py` | `LLMProvider`, `TranscriptionProvider`, `ImageProvider`, `AnimationProvider`, `TTSProvider`, `StorageProvider`, `PaymentProvider` e o retorno padrão `ProviderResult` |
| Implementações reais | `backend/app/providers/<fornecedor>.py` | Um arquivo por fornecedor |
| Mocks e "não configurado" | `backend/app/providers/media_ai.py`, `llm.py:MockLLM`, `payment.py:MockPaymentProvider` | Demonstração e testes; classes `No*` respondem "aguardando configuração" |
| Escolha do provedor | `backend/app/providers/registry.py` | `get_llm()`, `get_image()`, `get_animation()`, `get_tts()`, `get_transcription()`, `get_media_import()`, `get_storage()`, `get_payment()`; `status()`; `assert_enabled()` |
| Configuração | `backend/app/core/config.py` (`Settings`) + `backend/.env.example` | Variáveis, `provider(kind)`, travas `production_errors()` |
| Erros | `backend/app/core/errors.py` | `ProviderError`/`TechnicalError` (reembolsável), `UserInputError` (cobrado), `ProviderNotConfigured` (503, sem cobrança) |
| Jobs (processamento assíncrono e cobrança) | `backend/app/services/jobs.py` | `create_job` (reserva), `run_job`, `_handlers()`, `add_cost`, `set_stage`, `add_log`, `fail_job`, `discard_outputs` |
| Regras de negócio que usam o provedor | `backend/app/services/*.py` | Ex.: `clips.py` usa transcrição; `stories.py` usa imagem/voz/animação |
| Preços em créditos | `config.py` (`PRICE_*`) + `services/pricing.py` (`EDITABLE`, `pricing_table`) | Tabela editável no admin |
| Custo interno e câmbio | `jobs.add_cost`, `services/cost_engine.py`, `USD_BRL_RATE` | Quanto o CLIPIA paga ao fornecedor |
| Webhooks | `backend/app/api/user_routes.py` (`/payments/webhook/*`) + `services/payments.py` | Exemplo completo: Asaas |
| Tarefas periódicas | `backend/app/workers/celery_app.py` (beat) + `workers/tasks.py` | Reconciliação, limpeza, sincronizações |
| Testes | `backend/tests/` | Exemplos: `test_transcription_deepgram.py`, `test_animation_runway.py`, `test_image_gemini.py`, `test_tts_polly.py`, `test_asaas*.py` |

---

## 2. Primeiro decida: que tipo de integração é?

| Cenário | Exemplo | Esforço |
|---|---|---|
| **A. Alternativa a um tipo que já existe** (outra voz, outra IA de imagem, outro transcritor, outro gerador de vídeo) | Trocar/adicionar ao Polly um novo TTS | Menor: implementar a interface existente e registrar no `registry` |
| **B. Capacidade nova** (algo que nenhuma interface cobre hoje) | Um serviço de tradução de legendas | Maior: criar interface, getter no `registry`, rotas, serviço, job, preço |
| **C. Gateway de pagamento** | Outro gateway além do Asaas | Implementar `PaymentProvider` (veja Asaas) — exige cuidado extra com webhooks e idempotência |
| **D. Fornecedor assíncrono** (cria tarefa e devolve depois, por consulta ou webhook) | Runway (consulta periódica) | Padrão "criar → guardar id → esperar → retomar" |

---

## 3. Passo a passo — Cenário A (novo provedor para um tipo existente)

Exemplo guiado: um novo provedor de **transcrição** chamado `acme`. Troque os nomes conforme o seu caso.

### Passo 1 — Configuração (`backend/app/core/config.py`)

Adicione as variáveis perto das do provedor equivalente (ex.: bloco do Deepgram):

```python
ACME_API_KEY: str = ""                 # segredo: só via ambiente
ACME_MODEL: str = "nome-documentado"   # somente valores documentados pelo fornecedor
ACME_TIMEOUT_SECONDS: int = 600
ACME_USD_PER_MINUTE: float = 0.0       # tarifa oficial (preencher com a página de preços do fornecedor)
```

- Atualize o comentário do seletor: `TRANSCRIPTION_PROVIDER: str | None = None  # deepgram | acme | mock | none`.
- Em `production_errors()`, exija a chave quando o provedor for escolhido, seguindo o padrão existente:
  ```python
  if self.provider("transcription") == "acme" and not self.ACME_API_KEY:
      errors.append("TRANSCRIPTION_PROVIDER=acme exige ACME_API_KEY")
  ```
- Se o fornecedor cobra em dólar, inclua-o na regra que exige `USD_BRL_RATE > 0` (mesma função).
- Para segredos muito sensíveis, o projeto também usa `SecretStr` (ex.: `ASAAS_API_KEY`) — o valor só sai com `.get_secret_value()`.
- Acrescente **apenas os nomes** em `backend/.env.example` (valor vazio) e uma linha na tabela de credenciais de [DEPLOY.md](DEPLOY.md#7-integrações-que-dependem-de-credenciais).

### Passo 2 — O provedor (`backend/app/providers/acme.py`)

Modelo baseado em `deepgram.py`:

```python
import time
import httpx

from app.core.config import get_settings
from app.core.errors import ProviderError, ProviderNotConfigured
from app.providers.base import ProviderResult, TranscriptionProvider

API_URL = "https://api.acme.example/v1/transcribe"   # URL da documentação oficial
RETRY_STATUS = {429, 502, 503}                        # só o que o fornecedor documenta como transitório
ATTEMPTS = 3


class AcmeTranscription(TranscriptionProvider):
    name = "acme"
    is_mock = False

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self._transport = transport   # testes injetam httpx.MockTransport

    def configured(self) -> bool:
        return bool(get_settings().ACME_API_KEY)

    def _cost_cents(self, minutes: float) -> float:
        s = get_settings()
        return minutes * s.ACME_USD_PER_MINUTE * s.USD_BRL_RATE * 100   # centavos de REAL

    def transcribe(self, *, media_path, duration_seconds, language):
        if not self.configured():
            raise ProviderNotConfigured("Transcrição (Acme) aguardando configuração: defina ACME_API_KEY")
        body = self._post(media_path, language)
        try:
            segments = parse_response(body)            # função pura, fácil de testar
        except (KeyError, TypeError, ValueError) as e:
            raise ProviderError("Acme: resposta fora do formato documentado", provider=self.name, stage="transcribe") from e
        return ProviderResult(provider=self.name, is_mock=False, data={"segments": segments},
                              cost_cents=self._cost_cents(duration_seconds / 60))
```

**Requisição, autenticação, timeouts e retries seguros** — copie a lógica de `DeepgramTranscription._post`:

```python
def _post(self, path, language):
    s = get_settings()
    headers = {"Authorization": f"Bearer {s.ACME_API_KEY}"}   # formato que o fornecedor documenta
    with httpx.Client(timeout=httpx.Timeout(s.ACME_TIMEOUT_SECONDS, connect=15), transport=self._transport) as client:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                with open(path, "rb") as f:
                    r = client.post(API_URL, headers=headers, params={"language": language}, content=f)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                # nada chegou ao fornecedor: repetir NÃO gera cobrança em dobro
                if attempt < ATTEMPTS:
                    time.sleep(2 * attempt)
                    continue
                raise ProviderError("Acme: falha de conexão", provider=self.name, stage="transcribe") from e
            except httpx.HTTPError as e:
                # timeout DEPOIS do envio: o fornecedor pode ter processado (e cobrado) — NÃO repetir
                raise ProviderError("Acme: sem resposta no tempo limite", provider=self.name, stage="transcribe") from e
            if r.status_code in RETRY_STATUS and attempt < ATTEMPTS:
                time.sleep(2 * attempt)
                continue
            if r.status_code in (401, 403):
                raise ProviderError("Acme: chave de API recusada", code="provider_auth", provider=self.name, stage="transcribe")
            if r.status_code >= 400:
                raise ProviderError(f"Acme: erro HTTP {r.status_code}", provider=self.name, stage="transcribe")
            try:
                return r.json()
            except ValueError as e:
                raise ProviderError("Acme: resposta inválida", provider=self.name, stage="transcribe") from e
    raise ProviderError("Acme: falha após novas tentativas", provider=self.name, stage="transcribe")
```

Regras de retry adotadas no projeto:

| Situação | Repetir? | Por quê |
|---|---|---|
| Erro de conexão antes do envio (`ConnectError`, `ConnectTimeout`) | Sim, com espera crescente | O fornecedor não recebeu nada |
| 429 / 502 / 503 (quando documentados como transitórios) | Sim | Recusa sem processamento |
| Timeout **depois** do envio | **Não** | Pode ter processado e cobrado; repetir duplicaria o custo. A Runway registra o custo estimado e marca `animation_uncertain` |
| 401/403 | Não | `code="provider_auth"` — chave errada |
| 4xx de conteúdo recusado pelo fornecedor (políticas) | Não | Use um `code` específico (Gemini/Runway usam `content_policy`) |
| Resposta fora do formato | Não | `ProviderError` com mensagem clara |

**Interpretação da resposta:** isole o parsing numa função pura (`parse_response` no Deepgram) que converte o formato do fornecedor no formato que a interface promete (o docstring de `base.py` diz o formato de `data`). Assim os testes cobrem o parsing sem rede.

**Erros — qual classe usar** (`backend/app/core/errors.py`):

| Classe | Quando | Efeito no job |
|---|---|---|
| `ProviderNotConfigured` | Sem chave / desligado | 503, nada é reservado nem cobrado |
| `ProviderError` (é um `TechnicalError`) | Falha do fornecedor, rede, formato | Job falha, **reembolso integral**, saídas parciais descartadas |
| `UserInputError` | O problema é a entrada do usuário (ex.: idioma sem voz) | Job falha **com cobrança** — use com parcimônia e só quando for comprovadamente culpa da entrada |
| `TechnicalError` | Falha interna (arquivo ausente, render) | Reembolso integral |

Nunca coloque a chave, cabeçalhos de autorização ou dados pessoais na mensagem de erro ou no log.

### Passo 3 — Registrar no `registry` (`backend/app/providers/registry.py`)

```python
@lru_cache
def get_transcription():
    from app.providers.deepgram import DeepgramTranscription
    from app.providers.acme import AcmeTranscription

    return {"deepgram": DeepgramTranscription, "acme": AcmeTranscription,
            "mock": media_ai.MockTranscription}.get(get_settings().provider("transcription"), media_ai.NoTranscription)()
```

Pronto: com `TRANSCRIPTION_PROVIDER=acme` (e `ACME_API_KEY`), todo o AI Clips passa a usar o novo provedor sem mudar o serviço. `GET /api/v1/system/config` e o painel admin (`/admin/provedores`) mostram o status, e o admin pode desligá-lo (`assert_enabled`).

### Passo 4 — Custo interno

- Devolva `cost_cents` em **centavos de real** no `ProviderResult`. O serviço chama `jobs.add_cost(job, result)`, que soma em `generation_jobs.provider_cost_cents` (arredondando para cima).
- Preço do fornecedor em dólar → multiplique por `USD_BRL_RATE` (obrigatório em produção). Prefira o custo **informado pelo fornecedor na resposta** (a Runway usa `cost.credits`; o Gemini usa `usage`; o Polly usa `RequestCharacters`) e caia para a tarifa configurada só quando a resposta não trouxer o valor.
- **Não use a chave `"usage"` em `data`** para outra coisa: `add_cost` a interpreta como uso de tokens de LLM.
- Se o fornecedor cobra mesmo quando falha (ex.: recusa por segurança da Runway), registre o custo antes de lançar o erro — o padrão está em `services/animation.py:animate` (atributo `cost_cents` no erro).

### Passo 5 — Testes (`backend/tests/test_acme.py`)

Modelo de `test_transcription_deepgram.py` / `test_animation_runway.py`:

```python
import httpx, pytest
from app.core.config import get_settings
from app.core.errors import ProviderError
from app.providers import registry
from app.providers.acme import AcmeTranscription

@pytest.fixture
def keys(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ACME_API_KEY", "chave-falsa-de-teste")
    monkeypatch.setattr(s, "USD_BRL_RATE", 5.5)

def _provider(handler):
    return AcmeTranscription(transport=httpx.MockTransport(handler))

def test_envia_requisicao_documentada_e_registra_custo(keys, tmp_path):
    seen = []
    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={...})   # resposta copiada da documentação oficial
    ...
    assert seen[0].headers["Authorization"] == "Bearer chave-falsa-de-teste"

def test_timeout_depois_do_envio_nao_repete(keys, tmp_path):
    calls = []
    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("timeout", request=request)
    with pytest.raises(ProviderError):
        _provider(handler).transcribe(...)
    assert len(calls) == 1
```

Cubra no mínimo: formato da requisição (URL, cabeçalhos, corpo), parsing da resposta, cálculo do custo, cada classe de erro (401, 429 com retry, timeout sem retry, resposta inválida), "sem chave = `ProviderNotConfigured`" e o fluxo completo pela API com reembolso em falha (troque o provedor com `monkeypatch.setattr(registry, "get_transcription", lambda: p)` ou limpe o cache com `registry.get_transcription.cache_clear()`). Se mexer em configuração de produção, adicione um caso em `tests/test_production.py`.

### Passo 6 — Validação real (fora dos testes automatizados)

1. Crie uma conta/chave **de teste** no fornecedor (sandbox, se existir).
2. Em um ambiente local (`ENV=development`), configure a chave no `backend/.env` (nunca versionado) e `AI_PROVIDER_MODE=live`.
3. Execute uma chamada pequena, com custo mínimo, pela interface ou pela API; confira o resultado, o log do job (`/admin/jobs/{id}`) e o custo registrado contra o painel do fornecedor.
4. Teste uma falha proposital (chave inválida) e confirme o reembolso no extrato.
5. **Chamadas pagas exigem autorização prévia dos sócios.** Registre o que foi validado no PR.

---

## 4. Cenário B — capacidade nova

Além dos passos do Cenário A:

1. **Interface** em `providers/base.py`: uma classe abstrata herdando de `Provider`, com docstring dizendo o formato exato de `data`.
2. **Mock e "não configurado"** em `providers/media_ai.py` (siga `MockTranscription`/`NoTranscription`): o mock tem `is_mock=True` e produz algo claramente identificado como demonstração; o `No*` responde `configured() = False` e lança `ProviderNotConfigured`.
3. **Seleção:** em `config.py`, crie `XYZ_PROVIDER: str | None = None`; `Settings.provider("xyz")` passa a funcionar automaticamente (lê `XYZ_PROVIDER`; no modo mock devolve `"mock"`). Em `registry.py`, crie `get_xyz()` e inclua o tipo em `_LABELS` e em `status()`.
4. **Serviço** em `backend/app/services/xyz.py` com a regra de negócio, e **rotas** em `backend/app/api/` (normalmente `studio_routes.py` ou `user_routes.py`), usando `current_user`, `idempotency_key` e verificação de dono (`owned_project` em `user_routes.py`).
5. **Job assíncrono** (se a operação demora): veja a seção 5.
6. **Preço** (seção 6) e **permissão por plano**: adicione o novo tipo de job em `entitlements.JOB_TOOL` — tipo sem mapeamento é **bloqueado** quando o controle de planos estiver ligado.
7. **Frontend**: tipos em `frontend/lib/types.ts`, chamadas em `frontend/hooks/`, tela em `frontend/app/app/...`. O orçamento sempre vem do backend (nunca calcule preço no frontend).

---

## 5. Processamento assíncrono (jobs) e cobrança

Toda operação paga ou demorada vira um **job** (`generation_jobs`). O ciclo:

```mermaid
sequenceDiagram
    participant U as Usuário
    participant API as API (rota)
    participant J as jobs.create_job
    participant Q as Fila Celery
    participant W as Worker (run_job)
    participant P as Provedor
    U->>API: POST (com Idempotency-Key)
    API->>API: assert_project_idle / assert_enabled / provider.configured()
    API->>J: create_job(type_, cost, params, idem_key, is_mock)
    J->>J: mesma transação: cria job + reserva créditos
    J->>Q: enqueue (após commit)
    API-->>U: JobOut (status queued)
    Q->>W: jobs.run(job_id)
    W->>W: claim queued→running (só uma vez)
    W->>P: chamada ao provedor
    P-->>W: ProviderResult (data, cost_cents)
    W->>W: add_cost, grava arquivos, set_stage
    alt sucesso
        W->>W: captura créditos (final_credits ≤ reservado)
    else ProviderError/TechnicalError
        W->>W: reembolso integral + discard_outputs
    end
    U->>API: GET /jobs/{id} (polling)
```

Para criar um tipo de job novo:

1. Nome do tipo em `jobs.JOB_LABELS` (rótulo exibido) e handler em `jobs._handlers()`.
2. Na rota/serviço de início (padrão de `stories.start_generate`):
   - `assert_project_idle(db, user, project, idem_key)` — um job pago por projeto;
   - `registry.assert_enabled(db, "<tipo>")` e verificação de `configured()` **antes** de reservar;
   - `create_job(db, user=..., project=..., type_="xyz_run", cost=<créditos>, params={...}, idem_key=key, is_mock=p.is_mock)` — em produção, job mock é recusado.
3. O handler `handle_xyz(db, job)` roda no worker: use `set_stage(db, job, "etapa", progresso, "mensagem")` (faz commit — o usuário vê o progresso), `add_log(...)` e `add_cost(job, result)`. Se o resultado final custar menos que o reservado, grave `job.result["final_credits"]` — a diferença volta ao usuário (padrão do AI Clips).
4. Arquivos gerados: grave com `registry.get_storage().put_file(...)` numa chave que **contenha o id do job** (ex.: `users/{uid}/projects/{pid}/xyz/{sc.id}-{job.id}.ext`) e crie o `VideoAsset`. Assim, se o job falhar, `jobs.discard_outputs` apaga o que foi criado e restaura o estado anterior das cenas — o usuário nunca recebe de graça algo que foi reembolsado.
5. Erros: deixe `ProviderError`/`TechnicalError` subirem; `run_job` cuida de reembolsar, descartar e notificar.

**Fornecedor assíncrono (tarefa remota):** siga a Runway (`providers/runway.py` + `services/animation.py`): crie a tarefa, chame `on_task(task_id)` para **gravar o id no banco antes de esperar**, consulte o status com intervalo e prazo (`RUNWAY_TASK_TIMEOUT_SECONDS`), cancele tarefas que nem começaram ao estourar o prazo e permita `resume(task_id)` para retomar sem pagar de novo. Se o job cair no meio, a próxima tentativa encontra a tarefa e retoma.

---

## 6. Preço em créditos e integração com a carteira

1. Crie a chave de preço em `config.py`: `PRICE_XYZ_PER_MINUTE: int = N` (créditos; valor **aprovado pelos sócios** — não invente preço).
2. Torne-a editável no admin em `services/pricing.py:EDITABLE` (rótulo, grupo, mínimo, máximo) e exponha-a em `pricing_table()` se o frontend precisar mostrar.
3. Calcule o custo no backend (orçamento = cobrança): a rota de *quote* e a de início devem chamar **a mesma função** — o projeto tem testes que comparam orçamento e cobrança.
4. Passe o valor para `create_job(cost=...)`. A carteira faz reserva → captura → reembolso; você **não** mexe em saldo diretamente.
5. Nunca confie em valores vindos do frontend para cobrança.

---

## 7. Evitar cobranças duplicadas

| Camada | Mecanismo existente |
|---|---|
| Clique duplo / reenvio do navegador | Header `Idempotency-Key` (dependência `idempotency_key` em `core/deps.py`); par (usuário, chave) único em `generation_jobs` → devolve o mesmo job |
| Fila entregando a tarefa duas vezes | `run_job` só executa se conseguir mudar `queued → running` |
| Dois jobs no mesmo projeto | `assert_project_idle` (bloqueio de linha no PostgreSQL) |
| Reembolso repetido | Chave `job:{id}:refund` única no extrato |
| Fornecedor cobrando duas vezes | Não repetir após envio; guardar id de tarefa; reaproveitar resultado pago (cache da animação em `services/animation.py`) |
| Webhook repetido | Tabela `webhook_events` com (provedor, id do evento) único |

---

## 8. Webhooks

O exemplo completo é o Asaas (`POST /api/v1/payments/webhook/asaas` → `services/payments.py:handle_asaas_webhook`):

1. **Rota pública** no backend (sem login), com rate limit.
2. **Autenticar o remetente**: token próprio em cabeçalho comparado com `hmac.compare_digest` (Asaas) ou assinatura HMAC (Mercado Pago, `providers/payment.py`). O segredo do webhook é **diferente** da chave da API.
3. **Deduplicar** pelo id do evento (`webhook_events`).
4. **Não confiar no conteúdo**: use o webhook apenas como gatilho e **reconsulte o status na API do fornecedor**.
5. **Falha temporária** → responda 503 para o fornecedor reenviar; registre tentativas.
6. **Reconciliação**: uma tarefa periódica (fila `billing`, `payments.reconcile`) revisita itens pendentes, porque webhooks podem se perder.

---

## 9. Credenciais e segurança

- Variável de ambiente no servidor; `backend/.env` local **nunca** é versionado (`.gitignore` já bloqueia `.env*`, exceto `.env.example`).
- Em testes, `ENV=test` faz o `Settings` ignorar arquivos `.env` — nenhuma chave real chega aos testes.
- Nunca exponha a chave via `/system/config`, respostas da API ou logs.
- Se o fornecedor usa OAuth em nome do usuário (como o YouTube), criptografe tokens com Fernet (`TOKEN_ENCRYPTION_KEY`, ver `services/youtube.py`).
- Downloads de arquivos do fornecedor: só https, limite de tamanho e validação do conteúdo (a Runway confere o cabeçalho do MP4 e o ffprobe; não envia a chave ao CDN).

---

## 10. Checklist antes do Pull Request

- [ ] Interface respeitada (formato de `data` igual ao docstring de `base.py`).
- [ ] `configured()` falso sem chave; `ProviderNotConfigured` antes de qualquer cobrança.
- [ ] Retries apenas onde é seguro; timeout depois do envio não repete.
- [ ] `cost_cents` em centavos de real, com câmbio; custo de falhas cobradas pelo fornecedor registrado.
- [ ] Variáveis no `config.py`, nomes no `.env.example`, trava em `production_errors()`, linha em `DEPLOY.md`.
- [ ] Registro no `registry` (e `_LABELS`/`status()` se for tipo novo).
- [ ] Tipo de job em `JOB_LABELS`, `_handlers()` e `entitlements.JOB_TOOL` (se houver job novo).
- [ ] Preço aprovado, editável em `pricing.EDITABLE`, orçamento = cobrança.
- [ ] Testes sem rede cobrindo sucesso, erros, custo e reembolso; suíte completa verde.
- [ ] Nenhum segredo em código, testes, logs ou documentação.
- [ ] Documentação atualizada ([INTEGRACOES.md](INTEGRACOES.md), [DEPLOY.md](DEPLOY.md), [ENDPOINTS.md](ENDPOINTS.md) se houver rotas novas).

## 11. Preparar para produção

1. Chave de produção cadastrada **somente** no ambiente do servidor.
2. `production_errors()` passando (a API não sobe se faltar chave ou câmbio).
3. Teste real controlado aprovado (seção 3, passo 6) e custo conferido com a fatura do fornecedor.
4. Limites/cotas do plano contratado conhecidos (concorrência, requisições por minuto).
5. Admin: provedor habilitado em `/admin/provedores`; custos monitorados em `/admin/custos`.
6. Plano de reversão: voltar a variável `*_PROVIDER` para o provedor anterior (sem deploy de código).
