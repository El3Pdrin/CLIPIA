# PLANO DE CORREÇÃO — Riscos restantes do Asaas (P4, P6, P7, P8, P10 e infraestrutura)

**Data:** 15/12/2026
**Base:** commit `e92fd46`, que já corrigiu P1, P2, P3, P5 e P9.
**Natureza:** análise somente. Nenhum arquivo do projeto foi alterado, nenhuma migration foi criada e não houve acesso à API do Asaas.

**Endpoints do Asaas citados**, conferidos na documentação oficial:

| Endpoint | Função | Observação |
|---|---|---|
| `GET /v3/payments` | Lista cobranças | Aceita `externalReference`, `subscription`, `offset` e `limit` (máximo 100) |
| `GET /v3/subscriptions` | Lista assinaturas | Aceita `externalReference`, `status`, `includeDeleted`, `offset` e `limit` |
| `DELETE /v3/payments/{id}` | Exclui cobrança | Não devolve dinheiro já pago |
| `POST /v3/payments/{id}/refund` | Estorna cobrança | Cartão confirmado ou recebido; Pix recebido, com estorno parcial permitido. O boleto tem endpoint próprio, ainda não verificado. |

---

## Resumo e classificação

| # | Problema | Severidade | Precisa de migration? |
|---|---|---|---|
| P7 | Falha depois de a cobrança/assinatura ser criada é tratada como "nada criado" | **Alto** (é a base dos demais) | Não |
| P8 | Assinatura órfã continua ativa e cobrando o cliente | **Alto** | Não (usa os eventos e a auditoria) |
| P10 | Upgrade repetido gera duas cobranças | Médio | Sim (índice único de upgrade pendente) |
| P4 | Cobrança antiga em atraso deixa um assinante em dia como inadimplente | Médio (pode bloquear um cliente pagante após a tolerância) | Não |
| P6 | Registros sem solução travam a fila de reconciliação | Médio | Sim (campos de controle de tentativas) |
| INFRA | A reconciliação pode parar de rodar sem ninguém perceber | Médio | Não |

---

## P7 — Falha depois da criação: o sistema acredita que nada foi criado (ALTO)

### 1. Causa técnica

Em vários pontos, um único método do provedor faz o POST de criação e, em seguida, consultas complementares. Se o POST dá certo e uma consulta depois dele falha com 4xx, `outcome_unknown` conclui que nada foi criado. Pior: o identificador externo só é gravado depois que o método inteiro termina.

| Ponto de criação | POST | Consulta depois do POST | Efeito da falha |
|---|---|---|---|
| Pacote de créditos (`create_checkout`) | `POST /payments` | `GET /payments/{id}/pixQrCode` (`asaas.py:118-125`) | `rejected` com `uncertain=False` |
| Upgrade (`start_upgrade`) | o mesmo | o mesmo | Upgrade cancelado; a cobrança fica no Asaas |
| Assinatura (`subscriptions.start`) | `POST /subscriptions` | `GET /subscriptions/{id}/payments` (`asaas.py:156-169`, `204`) | `create_failed` com a assinatura já ativa no Asaas |
| Cliente (`ensure_customer`) | `POST /customers` | — | Já está coberto: a busca por `externalReference` roda antes de criar (`asaas.py:95-106`). Não exige mudança. |

### 2. Arquivos

`backend/app/providers/asaas.py`, `providers/base.py`, `providers/payment.py` (Mercado Pago e mock, para manter a mesma interface), `services/payments.py`, `services/subscriptions.py`, `api/user_routes.py` (endpoint para buscar o QR Code de novo) e, no frontend, `components/credits/checkout-panel.tsx` e `subscription-panel.tsx`.

### 3. Correção recomendada

1. **Separar a criação dos complementos no provedor.**
   - `create_checkout` e `create_subscription` passam a fazer **só o POST** e devolver o id e os campos que vêm na própria resposta (por exemplo `invoiceUrl` e `bankSlipUrl`).
   - Novos métodos `checkout_extras(id)` (QR Code do Pix) e `subscription_first_invoice(id)` buscam o resto.
2. **Gravar o id externo logo após o POST.** Gravar `provider_payment_id` ou `provider_subscription_id` com evento `created` e fazer `commit` **antes** de qualquer consulta complementar.
3. **Complementos que falham não desfazem nada.**
   - O pagamento ou a assinatura continua `pending`, com evento `extras_failed`.
   - A tela mostra "QR Code indisponível no momento, tente novamente".
   - Uma nova chamada (`GET /payments/{id}` / `refresh`) busca de novo o QR Code ou a fatura que faltam.
4. **Qualquer falha a partir do POST é tratada como incerta**, seja timeout, 5xx ou erro de parse da resposta. Só um 4xx devolvido **pelo próprio POST** significa "não criado".
5. **Auditoria.** Registrar `payment.created_after_uncertain` quando uma cobrança for recuperada depois de uma resposta incerta.
6. **Proteção contra nova cobrança.** Continua valendo a regra atual: nada é criado de novo sem antes consultar pela `externalReference`.

### 4. Riscos da implementação

- Muda o contrato dos provedores (Asaas, Mercado Pago e mock). Exige ajustar todos sem alterar o comportamento do Mercado Pago legado.
- O frontend precisa aceitar um pagamento `pending` sem QR Code e buscá-lo de novo.

### 5. Testes necessários

- **Unitários (API simulada):**
  - POST ok seguido de QR Code com 404: fica `pending`, o id está gravado e uma nova tentativa não gera outro POST;
  - POST ok seguido de 500 no GET de faturas da assinatura;
  - 4xx no próprio POST: `rejected` sem consulta;
  - resposta do POST sem JSON válido: incerto.
- **Integração (PostgreSQL):** o commit do id acontece antes das consultas complementares. Simular a queda do processo entre as duas etapas e confirmar que a reconciliação reaproveita o registro.
- **Sandbox:** criar um Pix e medir quanto tempo o QR Code leva para ficar disponível; criar uma assinatura e conferir quando a primeira fatura aparece.

### 6. Critério de resolvido

- Em todos os pontos da tabela, uma cobrança ou assinatura que existe no Asaas tem o id gravado localmente, mesmo que qualquer consulta posterior falhe.
- Nenhum teste produz um segundo POST para a mesma `externalReference`.

---

## P8 — Assinatura órfã continua cobrando o cliente (ALTO)

### 1. Causa técnica

Hoje a reconciliação só procura assinaturas perdidas quando o registro local **não tem** `provider_subscription_id` (`subscriptions.py:810+`, laço `lost`).

**Cenário:**
1. S1 é criada no Asaas, mas a resposta se perde.
2. A busca por `externalReference` ainda não encontra S1 (atraso do Asaas).
3. O usuário tenta de novo e S2 é criada e registrada.
4. S1 fica ACTIVE no Asaas, gerando faturas mensais.
5. Os webhooks de S1 viram `unknown_subscription`. Se o cliente pagar, recebe a cobrança mas não recebe créditos.

Há também um cancelamento que nunca é conferido: `_drop_orphan` confia apenas na resposta 2xx do `DELETE`.

### 2. Arquivos

`services/subscriptions.py` (`reconcile`, `_drop_orphan`, `start`), `providers/asaas.py` (`find_subscription_by_reference` com `exclude_id` e `created_since`; `get_subscription`), `services/payments.py` (tratamento de `unknown_subscription` no webhook).

### 3. Correção recomendada

1. **Nova varredura de órfãs na reconciliação**, para assinaturas com `provider_subscription_id` gravado:
   - procurar assinaturas `status=ACTIVE` com a mesma `externalReference`, **id diferente** do registrado e criadas a partir da **primeira tentativa do ciclo atual** (primeiro evento `creating` depois do último estado final);
   - considerar o caso só se o registro local foi criado ou recuperado há mais de 30 min, para não disputar com uma criação em andamento.
2. **Cancelar com segurança.**
   - **Só cancelar automaticamente** a órfã que não tem nenhuma cobrança paga (`CONFIRMED`/`RECEIVED`), conferido em `GET /subscriptions/{id}/payments`.
   - **Com cobrança paga:** não cancelar. Marcar `needs_review`, auditar e avisar a operação: decidir entre estorno ou crédito (decisão do proprietário).
3. **Confirmar o cancelamento.** Depois do `DELETE`, consultar `GET /subscriptions/{id}` e exigir `deleted=true` (ou status INACTIVE).
   - Sem confirmação: evento `cancel_unconfirmed` e nova tentativa na próxima rodada, com backoff (ver P6).
   - Depois de N tentativas: revisão manual.
4. **Webhook `unknown_subscription` com `externalReference` de um registro conhecido:** passar a disparar a mesma checagem de órfã para aquele registro, sem esperar a próxima rodada.
5. **Nunca cancelar a assinatura legítima.** A assinatura gravada em `provider_subscription_id` é sempre excluída da varredura, e todas as condições são conferidas de novo sob trava (padrão de P2/P3).

### 4. Riscos da implementação

- Cancelar a assinatura errada. Mitigação: o id registrado é sempre excluído; a janela de datas e o status ACTIVE são exigidos; nada com cobrança paga é cancelado.
- Uma chamada a mais ao Asaas por assinatura vigente em cada rodada. Mitigação: limitar a assinaturas com evento de criação incerta nos últimos 60 dias.

### 5. Testes necessários

- **Unitários:**
  - órfã sem pagamento é cancelada e o cancelamento confirmado;
  - órfã paga vai para revisão sem cancelamento;
  - a assinatura registrada nunca é cancelada;
  - `DELETE` ok mas GET ainda ACTIVE leva a `cancel_unconfirmed` e nova tentativa;
  - busca vazia logo após o POST, com a órfã aparecendo só na rodada seguinte (atraso simulado).
- **Integração (PostgreSQL):** varredura de órfãs concorrente com `start()` e com o webhook.
- **Sandbox:** criar uma assinatura com resposta descartada propositalmente (cliente de teste), confirmar que ela aparece na busca e medir o atraso; validar `DELETE` + GET; ver quais notificações o Asaas envia ao cliente de teste.

### 6. Critério de resolvido

- Em qualquer sequência de resposta perdida com atraso na busca, no máximo **uma** assinatura ACTIVE por registro local permanece no Asaas após duas rodadas da reconciliação.
- Órfãs pagas sempre geram um item de revisão e nunca um cancelamento automático.

---

## P10 — Upgrade duplicado (MÉDIO)

### 1. Causa técnica

- **Nova cobrança sem consulta:** quando a criação falha, `start_upgrade` (`subscriptions.py:586+`) marca o pagamento `rejected` e a mudança `canceled`. A próxima tentativa cria **outro** `Payment`, com outra `externalReference` (`upgrade:{sub}:{n}`), sem procurar a cobrança anterior.
- **A cobrança antiga continua pagável:** a reconciliação depois adota essa cobrança antiga. Se o cliente pagar as duas, a segunda vira `stale` (`subscriptions.py:697`) e precisa de estorno manual.
- **Sem chave de idempotência:** o frontend não envia `Idempotency-Key` no upgrade (`hooks/use-credits.ts`, risco E12 da auditoria geral).

### 2. Arquivos

`services/subscriptions.py` (`start_upgrade`, `_pending_change`, `apply_upgrade_status`, `_apply_upgrade`), `services/payments.py`, `providers/asaas.py` (novos `delete_payment` e `refund_payment`), `models.py` mais a migration 0017, `api/user_routes.py`, `frontend/hooks/use-credits.ts` e `subscription-panel.tsx`.

### 3. Correção recomendada

1. **Idempotência por operação.**
   - O frontend envia `Idempotency-Key` em `/subscriptions/upgrade`.
   - O backend grava a chave na `SubscriptionChange`.
   - A mesma chave devolve a mesma operação.
2. **Uma operação pendente por assinatura**, garantida no banco por um índice único parcial (`subscription_id` com `status='pending'`) na migration 0017. Ele cobre requisições simultâneas no PostgreSQL.
3. **Reaproveitar em vez de recriar.** Se a última tentativa terminou em criação incerta, a nova tentativa:
   - **reabre o mesmo Payment** e consulta a `externalReference` dele antes de qualquer POST, igual ao fluxo dos pacotes;
   - **se a cobrança existir**, adota e devolve essa cobrança;
   - **só cria outra** se a consulta confirmar que não há cobrança.
4. **Cobrança antiga que reaparece numa operação já encerrada:**
   - **ainda não paga:** `DELETE /v3/payments/{id}`, com auditoria;
   - **já paga e a mudança ficou `stale`:** estorno via `POST /v3/payments/{id}/refund`. **Automático ou manual é decisão do proprietário.** Boleto exige validar o endpoint próprio.
5. **Mantido:** o plano só muda depois do pagamento confirmado na API (já é assim).

### 4. Riscos da implementação

- Migration nova. Ela é aditiva e reversível, mas exige aprovação.
- Estorno automático mexe com dinheiro real em produção e deve ficar atrás de um flag desligado por padrão.

### 5. Testes necessários

- **Unitários:**
  - resposta perdida no upgrade seguida de nova tentativa: um único POST;
  - mesma chave de idempotência devolve a mesma operação;
  - duas chaves diferentes ao mesmo tempo: a segunda recebe 409;
  - cobrança antiga não paga é excluída;
  - cobrança antiga paga gera estorno, ou revisão se o flag estiver desligado;
  - a confirmação aplica o plano uma única vez.
- **Integração (PostgreSQL):** duas requisições de upgrade simultâneas, onde o índice único precisa barrar a segunda.
- **Sandbox:** `DELETE` de cobrança pendente; estorno de Pix e de cartão de teste; estorno de boleto conforme a documentação própria.

### 6. Critério de resolvido

- Em qualquer combinação de nova tentativa, resposta perdida ou requisição simultânea, existe no máximo **uma** cobrança de upgrade pagável por operação.
- Um eventual pagamento a mais é sempre estornado ou vira item de revisão, nunca fica esquecido.

---

## P4 — Cobrança antiga fora de ordem (MÉDIO)

### 1. Causa técnica

`apply_charge` (`subscriptions.py:384`) muda `active` para `past_due` diante de **qualquer** cobrança recusada, sem comparar a data de vencimento dela com o período atual.

Isso afeta dois caminhos:
- **Reconciliação:** processa as cobranças na ordem devolvida pelo Asaas, que não é garantida.
- **Webhook atrasado:** de uma cobrança antiga.

Como a cobrança paga mais nova já está registrada, ela é pulada e o status não volta para `active`. Cobranças removidas no Asaas também são vistas como `rejected`.

### 2. Arquivos

`services/subscriptions.py` (`apply_charge`, `reconcile`), `providers/asaas.py` (`list_subscription_charges`).

### 3. Correção recomendada

1. **Regra de precedência por vencimento.** Uma cobrança recusada ou vencida só muda o status da assinatura se:
   - for a **mais recente** entre as cobranças conhecidas da assinatura (nenhuma cobrança aprovada com vencimento igual ou posterior);
   - **e** o vencimento dela estiver dentro do ciclo atual (`current_period_end` menos um ciclo, menos a tolerância).

   Fora disso, ela é registrada com o evento `superseded`, sem mudar o status e sem notificar.
2. **Ordenar as cobranças por vencimento** (crescente) antes de aplicar na reconciliação.
3. **Ignorar cobranças `deleted`** em `list_subscription_charges`, igual a `first_subscription_payment`.
4. **Autocorreção.** Se a assinatura está `past_due` e existe uma cobrança aprovada com vencimento posterior ao da cobrança recusada, voltar para `active` na reconciliação, com evento e auditoria.
5. **Estorno de cobrança antiga:** continua retirando os créditos daquele ciclo (comportamento atual). Mudar o status da assinatura nesse caso depende da decisão sobre E7 (chargeback).

### 4. Riscos da implementação

- Deixar de marcar um inadimplente de verdade. Mitigação: a regra só ignora cobranças **superadas** por um pagamento mais novo. A cobrança vencida mais recente continua valendo.

### 5. Testes necessários

- **Unitários:**
  - cobrança paga em fevereiro e vencida em janeiro, aplicadas em qualquer ordem: termina `active`;
  - apenas a cobrança de fevereiro vencida: termina `past_due`;
  - webhook atrasado de cobrança antiga: nada muda;
  - cobrança `deleted`: é ignorada;
  - autocorreção de `past_due` indevido.
- **Integração:** reconciliação e webhook processando a mesma assinatura ao mesmo tempo.
- **Sandbox:** forçar uma cobrança vencida e uma paga na mesma assinatura; conferir a ordem e os campos devolvidos.

### 6. Critério de resolvido

- O status final da assinatura é o mesmo para **qualquer** ordem de aplicação das mesmas cobranças.
- Isso é comprovado por um teste que aplica as cobranças em todas as permutações.

---

## P6 — Registros que bloqueiam a reconciliação (MÉDIO)

### 1. Causa técnica

- **Pagamentos (`payments.reconcile`):** a fila é ordenada por `updated_at` e limitada a 200. Registros que nunca se resolvem não mudam `updated_at` e voltam ao topo a cada rodada:
  - pagamento recusado com certeza (4xx);
  - criação incerta sem nada encontrado;
  - órfão sem solução.
- **Assinaturas:** os laços `lost` e `due` não têm idade máxima, então assinaturas abandonadas são consultadas para sempre.
- **Sem controle de tentativas:** não há contador de tentativas nem estado de "intervenção manual". A rastreabilidade hoje depende só dos eventos, que têm limite de 50.

### 2. Arquivos

`models.py` mais a migration 0017 (aditiva), `services/payments.py`, `services/subscriptions.py`, `api/admin_routes.py` e, no frontend, `app/admin/pagamentos`.

### 3. Correção recomendada

1. **Campos de controle** em `payments` e `subscriptions`:
   - `reconcile_attempts` (inteiro);
   - `next_reconcile_at` (data e hora);
   - `reconcile_state` (`null` = normal, `manual` = fila manual, `done` = encerrado).
2. **Backoff exponencial.** A cada rodada sem solução, `next_reconcile_at = agora + min(30 min × 2^tentativas, 24 h)`.
3. **Fila manual (equivalente a dead-letter).**
   - Entram: os registros que atingem o máximo de tentativas (por exemplo 8, cerca de 3 dias) e as divergências (`REVIEW_KINDS`, `needs_review`).
   - O registro recebe `reconcile_state='manual'`, entrada de auditoria e log ERROR.
   - Nada é apagado.
4. **Fora da fila desde já:**
   - recusa certa (`create_failed` sem `uncertain`);
   - pagamentos com mais de 35 dias;
   - assinaturas pendentes abandonadas, depois que a primeira cobrança vence e o prazo de tolerância passa.
5. **Prioridade.** Ordenar por `next_reconcile_at`, com cobranças pagas pendentes e renovações próximas antes de checkouts abandonados.
6. **Recuperação manual.**
   - Tela no admin que lista os itens `manual`, com o histórico de eventos e auditoria.
   - Ações: "reconsultar agora" (zera o backoff) e "marcar resolvido", com motivo, registrado na auditoria.

### 4. Riscos da implementação

- Migration nova (aditiva e reversível).
- Um backoff mal calibrado atrasa um crédito legítimo. Mitigação: o webhook continua imediato, e o backoff só afeta a reconciliação.

### 5. Testes necessários

- **Unitários:**
  - mais de 200 registros sem solução não impedem a reconciliação de um pagamento pago;
  - o backoff cresce e respeita o teto;
  - o registro vai para a fila manual após N tentativas, com auditoria;
  - "reconsultar agora" volta o registro à fila;
  - recusa certa nunca entra na fila.
- **Integração (PostgreSQL):** desempenho da consulta com índice em `next_reconcile_at` e volume de 10 mil registros.

### 6. Critério de resolvido

- O tempo para reconciliar um pagamento pago com webhook perdido não depende da quantidade de registros sem solução.
- Todo registro fora da fila tem um estado explícito (`manual` ou `done`) e um rastro de auditoria.

---

## INFRA — Execução da reconciliação (MÉDIO)

### Situação atual (conferida)

| Item | Estado |
|---|---|
| `docker-compose.yml` | O serviço `worker-billing` existe, consome a fila `billing` com concorrência 1 e herda `restart: unless-stopped` e as variáveis do backend. Depende de `migrate` e de `redis` saudável. |
| Fila `billing` | Roteada em `celery_app.py`. Nenhum outro worker a consome. |
| Celery Beat | Agenda `payments.reconcile` a cada 1800 s com `expires=1500`. O arquivo do agendamento fica em `/data/work`. Deve haver **uma única instância** do beat. |
| Redis | Trava `lock:payments.reconcile` com expiração de 1200 s; Redis com AOF ligado. |
| Reinicialização | Os contêineres reiniciam sozinhos. Rodada interrompida: a trava expira em 20 min e a próxima rodada assume. |
| Logs | Erros por registro em WARNING; resultado em INFO só quando algo mudou; webhooks pendentes de revisão em ERROR. |
| Monitoramento | **Não existe**: não há Sentry, nem heartbeat, nem healthcheck do worker (`healthcheck: disable`). |
| Hospedagem | **Ainda não definida** (decisão pendente da auditoria geral). |

### Como pode parar sem aviso

1. **O `worker-billing` não sobe.** Isso acontece em hospedagem sem docker-compose ou quando alguém esquece o serviço. As tarefas ficam na fila `billing`, expiram em 25 min e são **descartadas sem erro visível**.
2. O beat está parado ou duplicado. Duplicado é contido pela trava, mas gera ruído.
3. O Redis fica indisponível. A tarefa falha e o erro só aparece no log do worker.
4. Exceções fora de `ProviderError` derrubam a rodada (P12 da auditoria).

### Correção recomendada

1. **Heartbeat.**
   - Ao terminar cada rodada, gravar `last_success_at` e o resumo (no Redis e numa linha de `app_settings`, ou tabela nova).
   - `/health/ready` passa a informar `billing_reconcile: stale` quando a última rodada bem-sucedida tiver mais de 2 h, sem derrubar a API.
   - O painel admin mostra a última execução.
2. **Alerta:** log ERROR mais notificação ao admin quando o heartbeat passar de 2 h. Integrar com o monitoramento escolhido na Etapa 8.
3. **Healthcheck do `worker-billing`:** `celery -A app.workers.celery_app inspect ping -d celery@$HOSTNAME`.
4. **Erros inesperados:** tratar `Exception` por registro (rollback, contador e log), sem derrubar a rodada.
5. **Documentação de hospedagem:** se o host não usar compose, exigir explicitamente três processos (`worker -Q default`, `worker -Q billing` e **um** `beat`) e um Redis persistente.

### Testes e critério de resolvido

- **Testes:**
  - unitário do heartbeat e da classificação `stale`;
  - unitário de exceção inesperada no meio da rodada;
  - teste em ambiente de homologação com compose: derrubar o `worker-billing` e confirmar que o alerta aparece em até 2 h.
- **Critério:** a falta da reconciliação por mais de 2 h é detectável pelo `/health/ready` e pelo painel admin, sem precisar ler logs.

---

## Testes transversais que continuam pendentes

- **PostgreSQL real:** travas (`FOR UPDATE` e `skip_locked`), índice único de upgrade, concorrência entre webhook, reconciliação e ações do usuário. Recomendo um job de CI com serviço Postgres e uma marca `@pytest.mark.postgres`.
- **Falhas de rede:** timeout antes e depois do POST, 5xx intermitente, resposta truncada ou sem JSON.
- **Homologação no Sandbox, com as suas credenciais de teste:**
  - ordem e status nas buscas por `externalReference`;
  - atraso até a cobrança ou assinatura aparecer na busca;
  - QR Code do Pix;
  - `DELETE` e estorno (Pix, cartão e boleto);
  - webhooks duplicados, atrasados e fora de ordem;
  - notificações enviadas ao cliente.

---

## Ordem recomendada de implementação

1. **P7: gravar o id logo após a criação.** É a base que reduz a chance de órfãos e duplicidades nos demais. Sem migration.
2. **P8: varredura e cancelamento confirmado de assinaturas órfãs.** É o maior risco financeiro restante para o cliente. Sem migration.
3. **P4: precedência por vencimento.** Correção local e de baixo risco. Sem migration.
4. **INFRA:** heartbeat, healthcheck do worker, erros inesperados por registro. Sem migration.
5. **P6: backoff e fila manual**, com a migration 0017 (aditiva).
6. **P10: idempotência de upgrade e índice único**, também na migration 0017. Exige a decisão sobre o estorno automático.
7. **Homologação no Sandbox** do conjunto e **testes em PostgreSQL** antes da produção.

## Decisões pendentes do proprietário

1. Aprovar a **migration 0017** (aditiva e reversível): campos de controle da reconciliação (P6) e índice único de upgrade pendente (P10).
2. **Estorno automático ou manual** para upgrade pago em duplicidade e para órfã paga (P8 e P10).
3. **Ambiente de hospedagem**, para fechar a documentação dos processos da reconciliação.

Nada foi implementado. Aguardo aprovação.
