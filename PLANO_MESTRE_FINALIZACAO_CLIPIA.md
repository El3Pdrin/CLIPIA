# PLANO MESTRE DE FINALIZAÇÃO — CLIPIA

Auditoria somente leitura, feita em 16/12/2026 sobre o commit `01e403e` (branch `master`).

Nada foi alterado durante a auditoria:
- código, configuração, banco e migrations ficaram intactos;
- não houve nenhuma chamada ao Asaas real;
- nenhum commit ou push foi feito.

A única exceção é este arquivo.

Legenda de classificação usada em todo o documento:

| Código | Significado |
|---|---|
| **(1)** | Implementado e funcional |
| **(2)** | Implementado parcialmente |
| **(3)** | Implementado só com simulação (mock) |
| **(4)** | Não implementado |
| **(5)** | Implementado, mas sem testes suficientes |
| **(6)** | Bloqueado por dependência externa ou decisão pendente |

Severidade dos problemas:
- **Crítico** impede o lançamento comercial.
- **Alto** traz risco financeiro ou de segurança relevante.
- **Médio** traz risco controlado ou funcionalidade incompleta.
- **Baixo** é ajuste.

---

## 1. Resumo executivo

O CLIPIA tem uma base sólida em quatro frentes:
- **Pagamentos:** integração com o Asaas, idempotência, recuperação de respostas perdidas, reconciliação periódica com monitoramento, e webhooks validados e idempotentes.
- **Créditos:** carteira com lotes, reserva, captura e reembolso.
- **Isolamento:** dados separados entre usuários e painel administrativo protegido.
- **Telas:** interface completa, ligada a endpoints reais.

**Ele ainda não pode ser vendido.** Há quatro bloqueios principais:

1. **As ferramentas principais não geram conteúdo real.** Não existe nenhum provedor real de imagem, voz (TTS), animação ou transcrição; só existem simulações. Em produção, AI Clips, AI Video 3D e a produção do Estúdio YouTube respondem 503. A única IA real é o LLM (Anthropic), usado em roteiros e textos, e nunca foi testada contra a API real.
2. **Nenhum fluxo financeiro foi homologado no Sandbox real do Asaas.** Toda a validação foi feita contra um Asaas simulado.
3. **O sistema nunca rodou em PostgreSQL, Redis, Celery, Docker ou FFmpeg reais.** Os 278 testes rodam em SQLite, com tarefas executadas na hora e FFmpeg desligado.
4. **A recuperação de senha não envia e-mail.** Em produção, quem esquecer a senha não recupera a conta.

Além disso, há riscos financeiros abertos:
- P10: cobrança duplicada no upgrade.
- P6: registros sem solução ocupam a fila da reconciliação.
- E4: um job concluído depois do tempo-limite entrega o conteúdo sem cobrar.
- Um problema novo, encontrado nesta auditoria: uma cobrança recuperada pela reconciliação pode ficar fora dela para sempre.
- As permissões por plano estão desligadas por padrão, e os quatro planos novos ainda não existem.

A AI Video Factory não está implementada: existe só um endpoint de orçamento, sem nenhuma tela.

Caminho recomendado:
1. Concluir a segurança financeira (FASE 1).
2. Homologar com PostgreSQL e com o Sandbox (FASE 2).
3. Corrigir a autenticação (FASE 3).
4. **Em paralelo**, decidir e contratar os provedores de IA (FASE 5), porque essa é a dependência mais longa e a que define se existe produto para vender.

---

## 2. Estado atual do projeto

| Área | Situação | Classificação |
|---|---|---|
| Backend: FastAPI, SQLAlchemy 2, Alembic (0001–0017), Celery, Redis | Completo em estrutura | (1)(5) |
| Frontend: Next.js 16, TypeScript, tema escuro roxo/preto | Telas completas, ligadas à API real | (1)(5), sem testes |
| Pagamentos Asaas | Robusto contra o Asaas simulado; não homologado | (5)(6) |
| Carteira de créditos | Completa | (1)(5): só SQLite |
| Planos e permissões | Lógica pronta, mas desligada por padrão; planos novos inexistentes | (2)(6) |
| Provedores de IA de mídia | Inexistentes | (3)(6) |
| AI Video Factory | Só o orçamento | (4) |
| Infraestrutura (Docker Compose) | Serviços definidos; nunca executados; faltam proxy, backup e alertas | (2) |
| Testes | 278 no backend; 0 no frontend; 0 de ponta a ponta | (5) |

---

## 3. Último commit e estado do Git

- **Branch:** `master`, sincronizada com `origin/master` (repositório privado `El3Pdrin/CLIPIA`).
- **HEAD:** `01e403e` "Monitora o worker billing: execuções, health check, painel admin e Docker". Histórico com 17 commits.
- **Commits financeiros recentes:**
  - `e92fd46`: E1, E2, P1, P2, P3, P5 e P9.
  - `6d83ace`: P7 e P8.
  - `2c10b42`: P4.
  - `01e403e`: INFRA (monitoramento).
- **Working tree:** limpa, exceto três relatórios não versionados de propósito: `AUDITORIA_GERAL_CLIPIA.md`, `AUDITORIA_E1_E2_E3_ASAAS.md` e `PLANO_CORRECOES_ASAAS_RESTANTES.md`. Este arquivo também fica fora do Git.
- **Migrations:** head `0017` (`billing_runs`, do monitoramento).

> **Atenção:** o plano anterior reservava a "migration 0017" para P6 e P10. Esse número já foi usado pelo monitoramento, então **P6 e P10 passam a ser a migration 0018** (ver §8.3).

**Comparação com os relatórios anteriores:**

| Item | O relatório dizia | Código atual |
|---|---|---|
| E1, E2 (resposta perdida) | Abertos | **Corrigidos** (`e92fd46`) e testados |
| Reconciliação periódica | Ausente | **Implementada** (beat a cada 30 min, fila `billing`, trava no Redis) e monitorada (`01e403e`) |
| P1, P2, P3, P4, P5, P7, P8, P9 | Abertos (auditoria E1–E3) | **Continuam corrigidos** (conferido no código e nos testes) |
| INFRA (monitoramento) | Pendente | **Concluído** (`01e403e`): `billing_runs`, heartbeats, `/health/ready`, painel admin |
| P6, P10 | Abertos | **Continuam abertos** (§8) |
| E3 a E20 (auditoria geral) | Abertos | **Todos continuam abertos** (§8–§11) |
| AI Video Factory: "tela Em breve" | — | Não há tela: só um item de menu desabilitado e o endpoint `POST /credits/factory-quote` |

---

## 4. Funcionalidades concluídas — (1), validadas com simulação

| Funcionalidade | Evidência |
|---|---|
| Cadastro e login (bcrypt, hash fictício contra ataque de tempo, 401 genérico) | `api/auth.py:47-66,146`; `test_auth.py` |
| Verificação de e-mail com bônus liberado uma vez | `auth.py:76-102`; `test_email_verification_releases_bonus_once` |
| Cookies HttpOnly, SameSite e Secure obrigatório em produção | `auth.py:43`; `config.py:223` |
| Proteção do admin: todas as 26 rotas `/admin` com `admin_user` | `test_admin.py`, `test_admin_phase9.py` |
| Isolamento entre usuários (projetos, jobs, arquivos) e URL assinada | `user_routes.py:296,440,448`; `test_isolation.py` |
| Headers de segurança, CORS restrito, erro 500 genérico, validações ao iniciar em produção | `main.py:62-97`; `config.py:214-280`; `test_production.py` |
| Asaas: criação de cobrança com idempotência, recuperação de resposta perdida, Pix (QR Code), boleto e cartão (URLs) | `payments.py:117-268`; `test_asaas*.py` |
| Webhook: token próprio, nova consulta à API, deduplicação, 503 em falha temporária | `payments.py:500-543` |
| Assinaturas: criação, renovação ancorada no vencimento, órfãs, eventos fora de ordem (P4), inadimplência | `subscriptions.py`; `test_asaas_out_of_order.py` (9 testes) |
| Upgrade proporcional (o plano muda só depois do pagamento) e bloqueio para excluir plano com assinantes | `subscriptions.py:782-812`; `admin_routes.py:476-485` |
| Reconciliação: beat, fila `billing`, trava, `skip_locked`, orçamento de 10 min, histórico e monitoramento | `celery_app.py`; `tasks.py`; `billing_monitor.py`; `test_billing_monitor.py` |
| Carteira: lotes com origem, consumo dos que vencem primeiro, reserva, captura e reembolso idempotentes, saldo nunca negativo | `credits.py:25-272`; `models.py:86-114` |
| Créditos anuais liberados por mês; acúmulo; pacotes adicionais | `payments.py:615-638`; `maintenance.py:58` |
| Alertas de 20%, 10% e 0% com deduplicação | `credit_alerts.py`; `test_credit_alerts.py` |
| Orçamento igual à cobrança, nova tentativa sem cobrar de novo | `test_youtube_quote_equals_charge_and_retry_never_charges_twice` |
| Preços aprovados iguais nos padrões do backend e no `.env.example` | `config.py:147-156`; `.env.example:131-143` (ver §5.3) |
| Publicação no YouTube só com confirmação explícita (invalidada se algo for editado) | `youtube_publish.py:185-189,295-318` |
| Telas do frontend sem chamadas a endpoints inexistentes e sem links quebrados | Verificação automatizada: 156 chamadas contra 225 rotas |
| Interface só mostra "Concluído" quando o backend informa sucesso | `job-progress.tsx:31,67`; `story-view.tsx:141` |

> Todos esses itens foram validados **só com SQLite e serviços simulados**. Nenhum foi validado com PostgreSQL, com o Sandbox real ou em produção (§15).

---

## 5. Funcionalidades parcialmente concluídas — (2)

### 5.1 Lista geral

| Funcionalidade | O que falta | Evidência |
|---|---|---|
| Recuperação de senha | O token é gerado, mas **nenhum e-mail é enviado** (E3) | `api/auth.py:177-188` |
| Logout | Só apaga o cookie; o token Bearer vale por 24 h (E11) | `auth.py:159-164` |
| Proteção contra força bruta | Só 10 por minuto por IP; sem bloqueio por conta | `ratelimit.py:50-57` |
| Rate limit | Cai para memória de forma permanente após uma falha do Redis (E14) | `ratelimit.py:22-24` |
| Upload | Valida tipo e duração, mas o corpo de até 2 GB é gravado antes de validar o tamanho (E15) | `clips.py:72-84` |
| Estornos e chargebacks | Os créditos são removidos, mas não há como pedir o estorno no Asaas (`refund_payment` não existe). Estados de pedido de estorno são tratados como definitivos (E6). Chargeback de assinatura mantém o acesso (E7) | `asaas.py:28-29`; `subscriptions.py:427-446` |
| Cancelamento de assinatura | Envia DELETE sem confirmar o resultado (a varredura de órfãs usa `cancel_confirmed`) | `subscriptions.py:307-308` |
| Downgrade | Agendado pela data de vencimento; com cobrança vencida em aberto, `updatePendingPayments` baixa o valor dela, o que gera `amount_mismatch` | `asaas.py:230`; `subscriptions.py:408-411` |
| Carência de 3 dias e bloqueio | Só vale com `PLAN_ACCESS_ENFORCED=1`, e o padrão é 0. Mesmo assim, o aviso diz "Novas gerações bloqueadas" | `entitlements.py:97`; `config.py:139`; `subscriptions.py:877-879` |
| Revisão manual de pagamentos | Existe só como eventos e auditoria; não há estado próprio nem fila no admin (P6) | `payments.py:379-383` |
| Reconciliação | Sem paginação nas listas do Asaas (P11). Uma exceção que não seja do provedor aborta a rodada inteira (P12) | `asaas.py:133,183,215`; `maintenance.py:72-73` |
| Máquina de estados dos jobs | Só a passagem de "na fila" para "em execução" é condicional; falha e sucesso gravam o status sem verificar o atual (E4) | `jobs.py:228,292,370-372` |
| Jobs: tempo máximo e cancelamento | `jobs.run` sem `time_limit`; o usuário não pode cancelar um job | `tasks.py:5` |
| Planos | A lógica de permissões existe, mas está desligada; só os planos legados existem | `config.py:139,189-202` |
| Plano gratuito | Ferramentas liberadas: clips e youtube_basic (só com permissões ligadas); sem limite de gerações | `config.py:142,206` |
| Importação por link (yt-dlp) | Integração real, nunca executada; versão não fixada; risco jurídico | `providers/media_import.py:64-141` |
| Render FFmpeg (clips, 3D, YouTube) | Código existe; nunca executado em teste | `media/ffmpeg.py` |
| Thumbnails | Composição, frame do vídeo e upload funcionam; a geração por IA depende do provedor de imagem | `youtube_production.py:955-1150` |
| Legendas | Só queimadas no vídeo; sem exportar SRT/VTT; o SRT é apagado | `clips.py:325` |
| Custo real do 3D | Soma só as imagens; TTS, animação e LLM ficam de fora (E10) | `stories.py:294,331-353` |
| Assinatura (frontend) | Sem diálogo de confirmação e sem `Idempotency-Key` (E12); o downgrade pelo seletor é imediato | `subscription-panel.tsx:145-158,266-276`; `use-credits.ts:56-91` |
| Compra de pacote (frontend) | Envia `Idempotency-Key`, mas não tem diálogo de confirmação; preços fixos de reserva viram compráveis quando a API falha (E17) | `checkout-panel.tsx:157,207` |
| Wizard do 3D | Cria o projeto antes do roteiro; o roteiro vai sem `Idempotency-Key` (E8) | `story-wizard.tsx:67-69` |
| Armazenamento R2 | Código existe; sem timeout ou retry; nunca testado | `storage.py:60-110` |
| Monitoramento | Billing monitorado; sem Sentry ou APM, sem alertas externos e sem monitor de disponibilidade | — |

### 5.2 Escolha de plano (frontend)

Assinar e trocar de plano pelo seletor não pedem confirmação. Cancelar e fazer upgrade pedem.

### 5.3 Conferência da tabela de preços aprovada

| Operação | Aprovado | Padrão no backend | `.env.example` |
|---|---:|---:|---:|
| Roteiro YouTube | 10 | 10 | 10 |
| Reescrita de roteiro (`PRICE_YT_SCRIPT_TOOL`) | 2 | 2 | 2 |
| Narração por minuto | 2 | 2 | 2 |
| Imagem por cena | 4 | 4 | 4 |
| Thumbnail | 4 | 4 | 4 |
| Metadados | 3 | 3 | 3 |
| Clips mínimo | 0 | 0 | 0 |

**Sem divergência nos padrões.** Não conferi substituições feitas no painel (`app_settings`) nem no `.env.local`, que não foi lido para não expor segredos.

O custo do AI Video 3D é variável:
- **com modelo de custo configurado:** créditos = teto(custo / (menor receita por crédito × (1 − margem))) (`cost_engine.py:53-92`);
- **sem modelo configurado:** tabela fixa de 18, 30, 55 e 125 créditos (`config.py:109-112`).

O valor final nunca passa do reservado, e a diferença é devolvida.

---

## 6. Funcionalidades simuladas — (3)

| Funcionalidade | Simulação | Consequência em produção |
|---|---|---|
| Geração de imagem | `MockImage` (PNG desenhado com Pillow) | `NoImage` → 503 |
| Voz (TTS) | `MockTTS` (silêncio) | `NoTTS` → 503 |
| Animação / vídeo | `MockAnimation` (não gera nada) | `NoAnimation` → 503 |
| Transcrição | `MockTranscription` | `NoTranscription` → 503: **AI Clips não funciona** |
| Download por link nos testes | `MockImporter` | O real (yt-dlp) existe, mas nunca foi validado |
| Asaas e Mercado Pago nos testes | `httpx.MockTransport` | Integração real nunca homologada |
| YouTube (OAuth, upload, Analytics) nos testes | Simulado | Real, mas depende de credenciais Google e aprovação do app |
| Render sem FFmpeg (modo simulado) | Grava um manifesto JSON no lugar do vídeo | Em produção falha com `render_unavailable` se não houver FFmpeg |

Proteções que já existem:
- Jobs simulados são recusados em produção (`jobs.py:58-60`).
- O frontend mostra o selo "Demonstração" quando o resultado é simulado.

**Não há risco de vender simulação como real**, mas também não há produto de mídia real.

---

## 7. Funcionalidades não implementadas — (4)

| Funcionalidade | Observação |
|---|---|
| **Provedores reais de imagem, TTS, animação e transcrição** | Não há nenhuma classe real (`registry.py:27-43`) |
| **AI Video Factory** | Só `POST /credits/factory-quote`. A flag `reuse` só zera o preço; não verifica resultados existentes. Sem orquestração, sem job, sem entrega, sem tela |
| **Quatro planos novos** (Clips, 3D, YouTube, All Access) | Não existem; os padrões são creator, pro, studio e agency |
| Limites de geração do plano gratuito | Listado como pendente em `config.py:206` |
| Estorno e exclusão de cobrança no Asaas | Faltam `refund_payment` e `delete_payment` (necessários para P10 e para órfãs pagas) |
| Fila de revisão manual no admin | Parte de P6 |
| Paginação nas consultas ao Asaas | P11 |
| Cancelamento de job pelo usuário | Só existe para lotes e publicações |
| Escolha de modelo, resolução e qualidade no 3D | Não existe no schema |
| Exportação de SRT/VTT e tradução de legendas | Tradução só aparece como preço, com o comentário "recurso ainda não disponível" |
| Troca entre ciclo mensal e anual | `change_plan` e upgrade mantêm o ciclo atual |
| Rotina que limpa diretórios temporários órfãos (`WORK_DIR`) | Só há `rmtree` em `finally` |
| Backup e restauração | Só uma frase no `DEPLOY.md` |
| Proxy reverso e HTTPS versionados | Só um exemplo de Caddy no `DEPLOY.md` |
| Sentry, APM e alertas externos | Ausentes |
| Testes de frontend, ponta a ponta e CI | `frontend/__tests__` vazio; sem Playwright ou Cypress; sem `.github` |

---

## 8. Problemas críticos

| ID | Problema | Evidência | Por que bloqueia |
|---|---|---|---|
| **C1** | Sem provedores reais de imagem, TTS, animação e transcrição | `registry.py:27-43`; `media_ai.py:70-99` | AI Clips, AI Video 3D e a produção do Estúdio respondem 503 em produção; não há produto principal para vender |
| **C2** | Fluxos financeiros nunca homologados no Sandbox real do Asaas | Testes só com `MockTransport` | Não há prova de que Pix, boleto, cartão, renovação, estorno e webhooks funcionam com o Asaas de verdade |
| **C3** | PostgreSQL, Redis, Celery, Docker e FFmpeg reais nunca executados | `conftest.py:6-26` (SQLite, execução na hora, FFmpeg desligado) | As travas de linha (`FOR UPDATE`), as 17 migrations, a trigger do extrato, o roteamento das filas e o render nunca foram provados |
| **C4** | Recuperação de senha sem envio de e-mail (E3) | `auth.py:184-187` (só registra o link no log fora de produção) | Cliente pagante sem como recuperar a conta |

### 8.1 Decisões que acompanham os críticos

- **C1:** escolha dos provedores e do orçamento de custo (§13).
- **C2:** credenciais Sandbox e URL pública para o webhook.

### 8.2 Alerta de produto ligado a C1

Mesmo com um provedor real de animação, **o render do AI Video 3D descarta o vídeo animado**. A saída `anim_{i}.mp4` é gerada, mas os itens enviados ao render levam só a imagem estática, que recebe um zoom (`stories.py:349-356`; `ffmpeg.py:121-133`). Conferido nesta auditoria.

O Estúdio YouTube, ao contrário, usa o MP4 animado (`youtube_production.py:860-864`).

### 8.3 Migration 0018: P6 e P10 numa única migration

**É viável e pode ser só de acréscimos.**

O que entra:
- **`payments` e `subscriptions`:**
  - `reconcile_attempts` (int, NOT NULL, `server_default` 0);
  - `next_reconcile_at` (timestamptz, aceita nulo);
  - `reconcile_state` (varchar(16), aceita nulo, CHECK em `manual` e `done`);
  - índice em (`provider`, `status`, `next_reconcile_at`).
- **`subscription_changes`:**
  - `idempotency_key` (varchar(100), aceita nulo) com unicidade em (`subscription_id`, `idempotency_key`);
  - **índice único parcial** em `subscription_id` com `status='pending'`, criado com `postgresql_where` e `sqlite_where` e espelhado em `models.py`.

Compatibilidade e cuidados:
- **PostgreSQL e SQLite:** ambos aceitam índice parcial (o SQLite desde a versão 3.8). O índice deve ser criado fora do `batch_alter_table`.
- **Registros antigos:** `next_reconcile_at` nulo significa "vencido agora", então não é preciso preencher nada.
- **Pré-checagem obrigatória:** se houver duas mudanças `pending` na mesma assinatura, a criação do índice falha. No PostgreSQL isso não deve ocorrer, porque há trava e cancelamento da mudança anterior (`subscriptions.py:683,688-698`). Em caso de duplicata, a decisão é sua: abortar a migration com mensagem clara, ou cancelar as antigas, o que altera dados.
- **Rollback:** remover os índices e depois as colunas; o downgrade perde os contadores de tentativas.
- **Desempenho:** no PostgreSQL 11 ou superior, adicionar coluna com default constante é só metadado. O `CREATE INDEX` comum trava escritas por pouco tempo, o que é aceitável no volume atual. Para tabelas grandes, considerar `CREATE INDEX CONCURRENTLY`.

---

## 9. Problemas altos

| ID | Problema | Evidência |
|---|---|---|
| **A1** | **E4: job concluído depois do tempo-limite é entregue sem cobrança.** O reaper falha o job e reembolsa sem condição. Quando o handler termina, `capture` retorna False, mas o status vira `succeeded` sem conferir o atual. Resultado: conteúdo grátis e o estado "reembolsado" junto com "concluído". Sem teste | `jobs.py:248-257,292,370-372`; `credits.py:226` |
| **A2** | **P10: upgrade duplicado.** Não há chave de idempotência (nem na rota, nem no frontend). Uma falha incerta vira `rejected` e `canceled`; a nova tentativa cria outro Payment e outra `externalReference` sem procurar a anterior. Se as duas forem pagas, uma vira `stale` e exige estorno manual. Não há índice único de mudança pendente | `user_routes.py:167-171`; `subscriptions.py:700-705,727-731,788-796` |
| **A3** | **NOVO (P16): cobrança recuperada pela reconciliação fica fora da reconciliação.** A reconciliação encontra a cobrança perdida de um pagamento `rejected` e grava o id, mas o status continua `rejected`. O pagamento deixa de ser elegível (que exige `rejected` sem id) e `refresh_from_provider` ignora o que não está `pending`. Se a cobrança for paga e o webhook se perder, **o cliente paga e não recebe os créditos**. Só o webhook corrige. Conferido nesta auditoria | `payments.py:384-390,416-427,362-366` |
| **A4** | **Assinatura sem confirmação e sem idempotência (E12).** Um clique cria a cobrança; o downgrade pelo seletor é imediato; `subscribe`, `change_plan` e `upgrade` não aceitam `Idempotency-Key` | `subscription-panel.tsx:145-158,266-276`; `use-credits.ts:56-91` |
| **A5** | **Permissões por plano e carência desligadas por padrão** (`PLAN_ACCESS_ENFORCED=0`). Inadimplentes nunca são bloqueados, os planos legados liberam tudo e o plano gratuito não tem limites. O aviso de "bloqueio" é falso nesse modo | `config.py:139`; `entitlements.py:97`; `subscriptions.py:877-879` |
| **A6** | **Abuso de custo no LLM (E9).** O roteiro 3D é gratuito, com limite de 5 por projeto sem trava (requisições simultâneas passam do limite). Criar projetos não tem limite. O único freio é o limite por IP (120 por minuto) | `stories.py:91-102`; `user_routes.py:399-404`; `studio_routes.py:33` |
| **A7** | **O 3D descarta a animação no render** (ver §8.2) | `stories.py:349-356` |
| **A8** | **Sem backup, restauração e alertas externos.** Só `pg_dump` citado; o volume de vídeos não tem backup; não há Sentry nem monitor de disponibilidade | `docs/DEPLOY.md:59` |
| **A9** | **Exposição na implantação:** portas da API (8000) e do frontend (3000) publicadas em todas as interfaces; senha padrão `clipia` no Postgres; Redis sem senha; sem proxy e HTTPS versionados | `docker-compose.yml:10,29,64-65,124-125` |
| **A10** | **Risco jurídico do download do YouTube via yt-dlp:** contraria os Termos do YouTube e só há uma autodeclaração de direitos do usuário. Depende de decisão sua | `media_import.py:31-90`; `schemas.py:332-338` |

---

## 10. Problemas médios

| ID | Problema | Evidência |
|---|---|---|
| M1 | **P6: fila da reconciliação ocupada por registros sem solução.** Ordem por `updated_at` com limite de 200; o `updated_at` não muda; recusas certas são reconsultadas; registros em revisão ocupam vaga; assinaturas perdidas sem idade máxima; sem backoff, sem contador e sem estado; sem índice em `payments.updated_at` | `payments.py:401-423`; `subscriptions.py:912-920` |
| M2 | E5: erros de domínio no meio do job (`Conflict`, `NotFound`, `InsufficientCredits`) são cobrados por inteiro como falha do usuário | `jobs.py:310-315`; `core/errors.py:15-36` |
| M3 | E6: `REFUND_REQUESTED`, `REFUND_IN_PROGRESS` e `AWAITING_CHARGEBACK_REVERSAL` viram estornado de forma definitiva; se o estorno for cancelado, os créditos não voltam | `asaas.py:28-29`; `payments.py:316,339` |
| M4 | E7: chargeback de cobrança de assinatura remove os créditos, mas a assinatura continua ativa e o período não volta | `subscriptions.py:427-446` |
| M5 | E11: logout não revoga o token Bearer (24 h) | `auth.py:159-164` |
| M6 | E14: o rate limit cai para memória por processo, para sempre, e a memória nunca é limpa; sem bloqueio por conta | `ratelimit.py:22-24` |
| M7 | E15: upload sem limite de corpo; o arquivo é gravado inteiro antes da validação (também no chat e nas referências de estilo); risco de encher o disco | `clips.py:72-84`; `chat_routes.py:178`; `youtube_routes.py:439` |
| M8 | Jobs: sem `time_limit`; worker de geração sem healthcheck e com 10 s para encerrar (renders longos são mortos e reentregues); jobs reentregues ficam até 6 h "em execução"; sem limite de CPU e memória | `tasks.py:5`; `docker-compose.yml:75-76` |
| M9 | Custo real incompleto: E10 (3D); custo do LLM sempre 0; clips nunca somam o custo do provedor | `stories.py:294`; `base.py:17` |
| M10 | Downgrade com cobrança vencida em aberto gera `amount_mismatch` (créditos não liberados; revisão manual). Inferido do código, sem teste | `asaas.py:230`; `subscriptions.py:408-411` |
| M11 | P12: uma exceção que não seja do provedor aborta a rodada; a etapa das assinaturas não roda | `maintenance.py:72-73` |
| M12 | E8: o wizard do 3D deixa projeto vazio; o roteiro vai sem `Idempotency-Key` | `story-wizard.tsx:67-69` |
| M13 | E16: o upload perde o corpo do erro (o 402 aparece sem detalhes); `window.open` depois de `await` pode ser bloqueado como popup | `lib/api.ts:138`; `checkout-panel.tsx:174`; `subscription-panel.tsx:272,329` |
| M14 | E17: preços de reserva fixos ficam compráveis quando a API falha e se desatualizam se o admin mudar os preços | `lib/constants.ts:3-7`; `checkout-panel.tsx:157` |
| M15 | Compra de pacote sem diálogo de confirmação | `checkout-panel.tsx:207` |
| M16 | Frontend sem nenhum teste automatizado e sem CI | `frontend/__tests__` inexistente |
| M17 | Sem exportação de SRT, sem tradução de legendas e sem troca entre mensal e anual | §7 |

---

## 11. Problemas baixos

| ID | Problema | Evidência |
|---|---|---|
| B1 | E13: lote vencido gastável por até 1 h; reembolso para lote vencido cria lote sem validade | `credits.py:104-108,142-150` |
| B2 | E18: FAQ sem boleto; saldo sem formatação no erro 402 | `lib/faq.ts:29-30`; `api-error.tsx:12` |
| B3 | E19: orçamento não vinculado à confirmação (preço alterado no meio da operação) | `stories.py:220-229`; `jobs.py:55-76` |
| B4 | E20: créditos de upgrade gravados como `subscription` reiniciam o ciclo dos alertas | `credit_alerts.py:47-53`; `subscriptions.py:774,801` |
| B5 | P11: sem paginação (listas de 10 e 100 itens) | `asaas.py` |
| B6 | Liberação da trava da reconciliação não atômica (GET seguido de DEL) | `tasks.py:65-66` |
| B7 | Traceback gravado em `job.logs` (exposto só ao admin) | `jobs.py:326` |
| B8 | A mesma `SECRET_KEY` assina o JWT, as URLs e o state do OAuth (hoje sem exploração possível) | `security.py:35-66`; `youtube.py:156-189` |
| B9 | yt-dlp sem versão fixa | `requirements.txt:18` |
| B10 | Pool do banco sem ajuste; logs sem rotação em db, redis e frontend; frontend sem healthcheck; `NEXT_PUBLIC_API_URL` embutido no build | `db.py:11-16`; `frontend/Dockerfile:10-14` |
| B11 | `stop_grace_period` de 12 min menor que o `soft_time_limit` de 15 min da reconciliação (só afeta rodadas acima do orçamento de 10 min) | `docker-compose.yml:95`; `tasks.py:35` |
| B12 | R2 sem timeout nem retry; cliente recriado a cada chamada | `storage.py:60-110` |

---

## 12. Dependências externas

| Dependência | Para quê | Situação |
|---|---|---|
| Asaas Sandbox: credenciais e URL pública de webhook | Homologação financeira | (6) Aguardando você |
| Asaas Produção (`ASAAS_ALLOW_PRODUCTION`) | Vender | (6) Depois da homologação |
| Anthropic (LLM) | Roteiros, reescrita, metadados, destaques | Integração real (1), nunca testada com a API real |
| Transcrição (STT com tempo por segmento) | AI Clips | (6) Não escolhido. Exemplos: OpenAI Whisper API, Deepgram, AssemblyAI, Google Speech-to-Text |
| Imagem (texto para imagem) | 3D, Estúdio, thumbnails | (6) Exemplos: OpenAI Images, Google Imagen, Stability AI, Black Forest Labs (FLUX) |
| Animação (imagem para vídeo) | 3D e Estúdio | (6) Exemplos: Runway, Luma, Kling, Google Veo, Pika |
| TTS em pt-BR | Narração | (6) Exemplos: ElevenLabs, OpenAI TTS, Google Cloud TTS, Azure Speech, Amazon Polly |
| Google Cloud (OAuth, YouTube Data e Analytics) | Publicação e analytics | Integração real; exige projeto, verificação do app OAuth e cota |
| SMTP transacional | Verificação de e-mail e recuperação de senha | Usado só na verificação |
| Armazenamento (R2/S3 ou disco local com backup) | Vídeos | (6) Decisão |
| PostgreSQL, Redis, FFmpeg, Docker | Execução | Nada instalado no ambiente local de desenvolvimento |
| Servidor próprio, domínio, DNS, TLS | Hospedagem | (6) Decisão |
| Sentry ou similar, monitor de disponibilidade | Observabilidade | (4) |

**Custos:** não informo preços de APIs. Os valores precisam ser levantados com cada fornecedor (preço por minuto de áudio, por imagem e por segundo de vídeo) antes da FASE 5.

**Riscos de dependência:**
- **LLM:** um único fornecedor. Mitigação: a interface `LLMProvider` permite trocar.
- **yt-dlp:** quebra com frequência e tem o risco de ToS.
- **FFmpeg:** depende do binário do sistema (já instalado na imagem Docker).
- **Animação:** fornecedores com custo alto por segundo e latência de minutos.

---

## 13. Decisões pendentes do proprietário

| # | Decisão | Opções e consequências técnicas e financeiras |
|---|---|---|
| D1 | **Provedores de IA** (STT, imagem, animação, TTS) | Define o custo por crédito, a margem e a latência. Sem eles não há produto (C1). Cada fornecedor exige chave, adaptador, testes e custo real no orçamento |
| D2 | **Custo máximo aceitável por operação e margem-alvo** | Calibra o `cost_engine` (modo "variable") e a tabela do 3D. O custo real acima do reservado é absorvido pela plataforma (regra atual) |
| D3 | **Estornos e chargebacks** | (a) Manter os créditos removidos com auditoria de falta (atual). (b) Bloquear a conta enquanto houver falta. (c) Suspender a assinatura em chargeback (E7). As opções (b) e (c) reduzem fraude, mas aumentam o suporte |
| D4 | **Estorno automático ou manual em cobrança duplicada** (P10 e órfã paga) | Automático: devolve o dinheiro rápido, mas mexe com dinheiro real (deve ficar atrás de um flag desligado por padrão). Manual: seguro, mas exige rotina diária na fila de revisão. Boleto exige validar o endpoint próprio |
| D5 | **Duplicatas pendentes na migration 0018** | Abortar e corrigir à mão, ou cancelar as antigas automaticamente (altera dados) |
| D6 | **Hospedagem definitiva** | Servidor próprio: custo fixo, mas você opera backup, TLS e segurança. Nuvem gerenciada: custo variável, menos operação. Afeta o FFmpeg (CPU) e o armazenamento |
| D7 | **Armazenamento de vídeos** | Disco local (barato, exige backup e tem limite de espaço) ou R2/S3 (escala e URLs assinadas; custo por GB e por saída de dados) |
| D8 | **Validade dos pacotes comprados** (`ADDON_CREDITS_VALID_DAYS`) | Prazo curto reduz passivo, mas gera reclamação; sem validade mantém um passivo contábil permanente |
| D9 | **Créditos após o cancelamento** (`SUBSCRIPTION_CREDITS_EXPIRE_DAYS_AFTER_END`) | Expirar já, depois de N dias, ou manter. Afeta a retenção e o passivo |
| D10 | **Limites dos planos e do plano gratuito** | Gerações por dia ou mês, duração e resolução. Sem limites, o plano gratuito vira vetor de custo (A6) |
| D11 | **Benefícios exclusivos de cada plano novo** (Clips, 3D, YouTube, All Access) e preços | Exige criar os planos, mapear as ferramentas (`tools`) e ligar `PLAN_ACCESS_ENFORCED`. Os legados creator, pro, studio e agency precisam de uma regra explícita de preservação |
| D12 | **Ligar `PLAN_ACCESS_ENFORCED`** | Liga as permissões e a carência de 3 dias; afeta todos os usuários atuais. Precisa de comunicação prévia |
| D13 | **Prioridade da AI Video Factory** | Só faz sentido depois dos provedores (D1). Escopo mínimo sugerido: orquestrar jobs existentes, reaproveitando resultados |
| D14 | **Download do YouTube via yt-dlp** (A10) | Manter (risco jurídico e de quebra), restringir a vídeos do próprio canal via OAuth, ou aceitar só upload. Exige parecer jurídico |
| D15 | **Mercado Pago (legado)** | Manter só leitura (atual) ou remover depois da migração. A regra vigente é não remover sem autorização |
| D16 | **Ferramenta de monitoramento e alertas** | Sentry (erros), monitor de disponibilidade e canal de alerta (e-mail ou WhatsApp) |

---

## 14. Arquivos envolvidos em cada etapa

| Fase | Arquivos principais |
|---|---|
| **1. Segurança financeira** | `backend/app/services/payments.py` (P6, P16), `services/subscriptions.py` (P10, E7, M10), `providers/asaas.py` (`delete_payment`, `refund_payment`, E6, paginação), `models.py` com a nova `alembic/versions/0018_*.py`, `api/user_routes.py` (idempotência no upgrade e na assinatura), `api/admin_routes.py` com `frontend/app/admin/pagamentos` (fila manual), `services/jobs.py` (E4, E5, máquina de estados), `workers/tasks.py` (`time_limit`), `services/maintenance.py` (P12), `frontend/hooks/use-credits.ts` e `components/credits/subscription-panel.tsx` (E12), testes `tests/test_asaas*.py`, `test_pipelines.py`, `test_credits.py` |
| **2. Homologação financeira** | `backend/.env` de Sandbox (fora do Git), `docker-compose.yml`, roteiro de homologação, testes de integração em PostgreSQL (novo `conftest` opcional com `DATABASE_URL` Postgres) |
| **3. Segurança e autenticação** | `api/auth.py` (E3, E11), `services/mailer.py`, `core/ratelimit.py` (E14, bloqueio por conta), `core/security.py` (B8), `main.py` com o proxy (limite de corpo, E15), `services/clips.py`, `services/stories.py` (E9), `api/user_routes.py` (limite de projetos e cotas) |
| **4. Planos e permissões** | `core/config.py`, `services/pricing.py`, `services/entitlements.py`, `services/subscriptions.py`, possível migration, `frontend/components/pricing/*`, `components/credits/subscription-panel.tsx`, `app/admin/precos` |
| **5. Provedores de IA** | `providers/media_ai.py`, `providers/registry.py`, `providers/base.py`, `core/config.py`, `.env.example`, `services/stories.py` (usar a animação no render, E10), `services/clips.py`, `services/youtube_production.py`, `services/cost_engine.py`, `media/ffmpeg.py` |
| **6. AI Video Factory** | Novos modelos, rotas e serviço (`services/factory.py`), migration, `cost_engine.factory_quote`, `frontend/app/app/factory`, `components/app-shell.tsx` |
| **7. Infraestrutura** | `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, configuração do proxy (Caddy), scripts de backup e restauração, `docs/DEPLOY.md`, `core/db.py` (pool) |
| **8. Frontend** | `frontend/components/**`, `lib/api.ts` (E16), `lib/constants.ts` (E17), `lib/faq.ts` e `components/api-error.tsx` (E18), `components/stories/story-wizard.tsx` (E8), `frontend/__tests__/**`, configuração de E2E |
| **9 e 10. Homologação e lançamento** | Termos, privacidade, política de reembolso (`frontend/app/termos`, `privacidade`), checklist, scripts de carga |

---

## 15. Testes necessários

### 15.1 Situação atual da validação

| Nível | Situação |
|---|---|
| Testado localmente (SQLite) | **Sim**: 278 testes passando, 1 ignorado (detalhe na §15.3) |
| Testado com mocks | **Sim**: todo provedor externo (Asaas, IA, YouTube, yt-dlp) |
| Testado com PostgreSQL | **Não** |
| Testado com Redis, Celery e Docker reais | **Não** |
| Testado com FFmpeg real | **Não** |
| Testado com serviços reais (IA, Google, SMTP) | **Não** |
| Homologado no Sandbox do Asaas | **Não** |
| Validado em produção | **Não** |
| Frontend: tipos e lint | `tsc` e `eslint` rodados (§15.3); **0 testes** de componente ou fluxo; sem E2E e sem CI |

### 15.2 Testes a criar

1. **Financeiros (FASE 1):**
   - P6: mais de 200 registros sem solução não atrasam um pagamento pago; backoff com teto; fila manual com auditoria.
   - P10: resposta perdida no upgrade com um único POST; mesma chave devolve a mesma operação; simultâneos recebem 409; cobrança antiga é excluída ou estornada.
   - P16: cobrança recuperada e paga depois com webhook perdido gera crédito.
   - E4: job que termina depois do timeout não entrega conteúdo e não muda de status.
   - E5: erro de domínio é reembolsado.
   - E6 e E7: transições de estorno e chargeback.
2. **PostgreSQL (FASE 2):**
   - todas as migrations do zero e o downgrade;
   - trigger do extrato imutável;
   - concorrência real: webhooks simultâneos, reconciliação junto com webhook, reservas simultâneas, upgrade simultâneo barrado pelo índice.
3. **Sandbox do Asaas (FASE 2):** Pix, boleto e cartão de teste; renovação; recusa; vencimento; exclusão; estorno de Pix e cartão; chargeback simulado; webhooks reais com token; reconciliação com webhook desligado.
4. **Autenticação (FASE 3):** e-mail de recuperação entregue (SMTP de teste); logout revoga o token; bloqueio por conta; limite de corpo no upload.
5. **Provedores (FASE 5):** testes de contrato por fornecedor, com custo real registrado; smoke test de render com FFmpeg real (clips, 3D, YouTube); 3D usando a animação.
6. **Infraestrutura (FASE 7):** build das imagens; `docker compose up` com os healthchecks verdes; ensaio de backup e restauração; reinício de worker no meio de um job.
7. **Frontend (FASE 8):** Vitest para checkout, assinatura, carteira e autenticação; E2E (Playwright) de cadastro, compra (Sandbox), geração e exportação; teste visual em mobile e desktop.
8. **Carga (FASE 10):** API, webhooks e filas sob volume esperado.

### 15.3 Verificações executadas nesta auditoria

Backend: 278 testes passando e 1 ignorado. Frontend: `tsc` e `eslint` sem erros e `next build` concluído. Detalhes na seção "Verificações executadas", ao final do documento.

---

## 16. Riscos financeiros

| Risco | Gravidade | Situação |
|---|---|---|
| Cliente paga e não recebe créditos (P16 com webhook perdido) | Alta | Aberto |
| Cobrança duplicada no upgrade (P10) | Alta | Aberto; exige estorno manual |
| Conteúdo entregue sem cobrança (E4) | Alta | Aberto |
| Custo de IA sem limite no plano gratuito ou no roteiro 3D (E9, D10) | Alta, quando houver provedores pagos | Aberto |
| Custo real acima do cobrado (E10; LLM com custo 0; margem não calibrada) | Média a alta | Depende de D1 e D2 |
| Inadimplentes sem bloqueio (`PLAN_ACCESS_ENFORCED=0`) | Média | Decisão D12 |
| Pedido de estorno remove créditos para sempre (E6); chargeback mantém o acesso (E7) | Média | Aberto |
| Cobrança cheia por erro de domínio (E5): risco de reclamação ou chargeback | Média | Aberto |
| Downgrade com cobrança vencida fica em revisão (M10) | Média | Aberto |
| Fila da reconciliação travada por registros sem solução (P6) | Média | Aberto |
| Concorrência no PostgreSQL não provada | Alta até ser testada | FASE 2 |
| Saldo negativo | Baixa: há proteção no banco e no código | OK |
| Créditos liberados sem pagamento confirmado | Baixa: só depois de consultar a API | OK |

---

## 17. Riscos técnicos

| Risco | Gravidade |
|---|---|
| Nenhum provedor de mídia real (C1); 3D descarta a animação (A7) | Crítica |
| Stack nunca executada fora de SQLite e modo imediato (C3) | Crítica |
| Sem backup e restauração (A8) | Alta |
| Exposição de portas e senhas padrão (A9) | Alta, na implantação |
| Render longo morto em 10 s no deploy; sem limite de CPU e memória; jobs sem `time_limit` (M8) | Média |
| Disco cheio por upload grande (M7) ou temporários órfãos (§7) | Média |
| yt-dlp: quebra e risco jurídico (A10, B9) | Média |
| Frontend sem testes e sem CI (M16): regressões passam despercebidas | Média |
| Rate limit degradado em múltiplos processos (M6) | Média |
| Dependência de um único LLM | Baixa (interface permite trocar) |

---

## 18. Estimativa de complexidade por etapa

| Fase | Complexidade | Motivo |
|---|---|---|
| 1. Segurança financeira | **Alta** | P6, P10 e P16, migration 0018, E4, E5, E6 e E7, estorno no Asaas, fila manual no admin |
| 2. Homologação financeira | **Média** | Depende de credenciais, URL pública e ambiente com PostgreSQL |
| 3. Segurança e autenticação | **Média** | E-mail, revogação de token, bloqueio por conta, limite de corpo, cotas |
| 4. Planos e permissões | **Média** | A lógica existe; falta definir os quatro planos, migrar e preservar os legados, ligar o flag, testar |
| 5. Provedores de IA | **Alta** | Quatro integrações, custo real, render real, correção do 3D |
| 6. AI Video Factory | **Alta** | Módulo novo inteiro (modelo, orquestração, reaproveitamento, tela) |
| 7. Infraestrutura | **Média** | Proxy e TLS, backup, alertas, limites, healthchecks |
| 8. Frontend e experiência | **Média** | Confirmações, E16, E17, E18, E8, testes e E2E, revisão visual |
| 9. Homologação final | **Média** | Roteiro completo, ponta a ponta |
| 10. Lançamento | **Média** | Documentos legais, suporte, carga, recuperação de desastre |

---

## 19. Ordem recomendada de implementação

A sequência segue as fases propostas, com dois ajustes de segurança:

1. **FASE 1 — Segurança financeira:**
   - P16 primeiro (pequeno e de impacto alto);
   - depois E4 e E5 (máquina de estados dos jobs), P10 com idempotência na assinatura (E12 no backend), P6 e a migration 0018;
   - E6, E7 e P12;
   - `refund_payment` e `delete_payment`, atrás de um flag, conforme D4.
2. **FASE 2 — Homologação financeira:** primeiro PostgreSQL e Docker locais (C3), depois o Sandbox do Asaas (C2).
3. **FASE 3 — Segurança e autenticação:** E3 (bloqueador), E11, bloqueio por conta, E14, E15 e cotas contra abuso (E9).
4. **FASE 5 em paralelo, como decisão:** escolher os provedores (D1, D2) já durante as fases 1 a 3, porque contratação e testes levam tempo. A implementação vem depois da FASE 4.
5. **FASE 4 — Planos e permissões:** quatro planos, preservação dos legados, `PLAN_ACCESS_ENFORCED`, limites do plano gratuito (D10 a D12).
6. **FASE 5 — Provedores reais de IA:** STT (desbloqueia o AI Clips), imagem e TTS (Estúdio e 3D), animação (corrigir A7), custo real (E10).
7. **FASE 6 — AI Video Factory.**
8. **FASE 7 — Infraestrutura:** começar o mínimo (proxy, portas, senhas, backup) antes da FASE 2 com o Sandbox público.
9. **FASE 8 — Frontend e experiência.**
10. **FASE 9 — Homologação final.**
11. **FASE 10 — Preparação para o lançamento.**

---

## 20. Critérios objetivos para considerar o CLIPIA pronto para lançamento

O CLIPIA só estará pronto quando **todos** os itens abaixo forem verdadeiros e comprovados:

1. **Nenhum problema crítico ou alto aberto** (§8 e §9), ou cada um aceito por escrito por você.
2. **Suíte do backend verde em PostgreSQL**, incluindo as migrations do zero e o downgrade, e os testes de concorrência.
3. **Homologação completa no Sandbox do Asaas**, com evidências:
   - Pix, boleto e cartão;
   - assinatura mensal e anual;
   - renovação, upgrade, downgrade e cancelamento;
   - recusa, vencimento, exclusão, estorno e chargeback;
   - webhook perdido recuperado pela reconciliação;
   - nenhum crédito duplicado e nenhum pagamento sem crédito.
4. **Pelo menos um provedor real** de STT, imagem, TTS e animação integrado, com custo real registrado e margem conferida. AI Clips, 3D e Estúdio produzem vídeo real renderizado com FFmpeg.
5. **Recuperação de senha por e-mail funcionando** e logout que revoga a sessão.
6. **Planos definitivos publicados**, com `PLAN_ACCESS_ENFORCED` ligado, legados preservados e plano gratuito com limites.
7. **Infraestrutura de produção:**
   - HTTPS com domínio, portas internas fechadas, senhas fortes;
   - backup diário com restauração ensaiada;
   - healthchecks verdes;
   - alertas externos ativos;
   - monitoramento financeiro sem degradação por 7 dias.
8. **Testes de frontend e E2E** dos fluxos críticos (cadastro, compra, geração, assinatura) passando.
9. **Teste de carga** no volume esperado, sem erro financeiro.
10. **Documentos legais publicados** (termos, privacidade, política de reembolso) e canal de suporte ativo.
11. **Ensaio de recuperação de desastre** (restaurar banco e vídeos num servidor limpo) feito com sucesso.

---

## Tabela de acompanhamento

| Etapa | Situação atual | Prioridade | Dependências | Critério de conclusão |
|---|---|---|---|---|
| P16: cobrança recuperada fora da reconciliação | Aberto (novo) | Alta | — | Teste "recuperada, paga e com webhook perdido" credita uma vez |
| E4 e E5: máquina de estados dos jobs | Aberto | Alta | — | Transições condicionais; job vencido nunca vira `succeeded`; erro de domínio reembolsado; testes |
| P10: upgrade idempotente | Aberto | Alta | Migration 0018, D4 | No máximo uma cobrança pagável por operação; teste concorrente em PostgreSQL |
| E12: idempotência e confirmação na assinatura | Aberto | Alta | — | Chave de idempotência em `subscribe`, `change_plan` e `upgrade`; diálogos no frontend |
| P6: backoff e fila manual | Aberto | Média | Migration 0018 | O tempo para reconciliar um pago não depende do volume sem solução; tela de revisão no admin |
| Migration 0018 (P6 e P10) | Não criada | Alta | D5 | Upgrade e downgrade testados em SQLite e PostgreSQL; pré-checagem de duplicatas |
| E6, E7, M10, P12 | Abertos | Média | D3 | Testes das transições de estorno, chargeback e downgrade em atraso |
| Estorno e exclusão no Asaas | Não implementado | Média | D4, Sandbox | `delete_payment` e `refund_payment` validados no Sandbox, atrás de flag |
| INFRA: monitoramento da reconciliação | **Concluído** (`01e403e`) | — | — | Mantido; alerta externo pendente (A8) |
| Homologação com PostgreSQL e Docker | Não iniciado | Crítica | Ambiente | Suíte e migrations verdes em PostgreSQL; `compose up` saudável |
| Homologação no Sandbox do Asaas | Não iniciado | Crítica | Credenciais, URL pública | Matriz do critério 3 com evidências |
| E3: e-mail de recuperação de senha | Aberto | Crítica | SMTP | E-mail entregue em teste; link de uso único |
| E11, E14, E15, E9 | Abertos | Alta/Média | — | Logout revoga; rate limit compartilhado; limite de corpo; cotas por usuário |
| Planos novos e permissões | Não implementado | Alta | D10, D11, D12 | Quatro planos ativos; legados preservados; flag ligado; testes |
| Provedores de IA (STT, imagem, TTS, animação) | Só simulados | Crítica | D1, D2 | Vídeo real produzido em cada ferramenta; custo real registrado |
| 3D usando a animação no render (A7) | Aberto | Alta | Provedor de animação | Vídeo final contém os clipes animados |
| Custo real completo (E10, LLM, clips) | Parcial | Média | D1 | O custo de cada job reflete todos os provedores |
| AI Video Factory | Não implementado | Média | Provedores, D13 | Orquestração com reaproveitamento e entrega, sem cobrança dupla |
| Proxy, HTTPS, portas, senhas | Não implementado | Alta | D6 | Só a porta 443 exposta; TLS válido |
| Backup e restauração | Não implementado | Alta | D6, D7 | Backup diário e restauração ensaiada |
| Alertas externos e Sentry | Não implementado | Média | D16 | Alerta recebido num teste de falha |
| Limites de recursos, `time_limit`, healthcheck do worker | Parcial | Média | — | Configurados e testados no compose |
| Frontend: E8, E16, E17, E18, confirmação na compra | Abertos | Média | — | Corrigidos e cobertos por teste |
| Testes de frontend, E2E e CI | Não implementado | Média | — | Fluxos críticos cobertos; CI rodando a cada push |
| Documentos legais e suporte | Existem termos e privacidade; não auditados juridicamente | Média | Jurídico | Publicados e revisados |
| Teste de carga e recuperação de desastre | Não iniciado | Média | Infraestrutura | Metas atingidas; ensaio documentado |

---

## Verificações executadas

| Verificação | Resultado |
|---|---|
| `pytest` (backend completo, SQLite) | **278 passaram, 1 ignorado** (6 min 32 s). O ignorado é `test_youtube_channels.py:207`: o pacote `cryptography` não está instalado no `.venv` local, embora esteja no `requirements.txt` |
| `alembic heads` | `0017 (head)` |
| `tsc --noEmit` (frontend) | 0 erros |
| `eslint .` (frontend) | 0 erros, 5 avisos (os mesmos das auditorias anteriores) |
| `next build` | Concluído sem erros, com todas as rotas geradas |
| Vitest | Sem arquivos de teste |

Além disso:
- Revisão do código por área, somente leitura.
- Comparação com os três relatórios anteriores.
- Conferência direta no código dos achados novos (A3/P16 e A7) e dos abertos E3 e E4.

### Limitações

Não foi possível verificar:
- a interface renderizada em mobile e desktop (a revisão do frontend foi feita no código);
- o PostgreSQL, o Redis, o Celery, o Docker e o FFmpeg reais (não instalados);
- os provedores reais e o Sandbox do Asaas (proibido ou sem credenciais);
- o conteúdo do `.env.local` (não lido para não expor segredos) e substituições feitas no painel admin.
