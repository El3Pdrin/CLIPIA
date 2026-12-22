# AUDITORIA — Correções E1, E2 e E3 do Asaas

**Data:** 14/12/2026
**Estado:** alterações não commitadas na branch `master`. Nenhum arquivo do projeto foi alterado nesta auditoria; este relatório é o único arquivo novo.

**Método:**
- Revisão independente feita por um revisor sem acesso às conclusões do autor, só ao código e ao diff.
- Revisão própria em paralelo.
- Cada achado foi conferido no código.
- Rodei `pytest tests/test_asaas.py tests/test_asaas_recovery.py`: 24 testes passaram, todos contra a API do Asaas simulada e SQLite.
- A suíte completa havia passado antes: 244 testes ok e 1 pulado.

---

## 1. Resumo

A base do desenho está correta e pode ser mantida:
- Uma nova tentativa sempre consulta o Asaas antes de criar cobrança ou assinatura. Se a consulta falhar, nada é criado.
- Créditos só são liberados por `apply_status`, com chaves idempotentes.
- Divergências ficam registradas na auditoria.

Ainda assim, a revisão encontrou **3 problemas altos**:
1. Na assinatura, a busca não filtra pelo status. O sistema pode adotar uma assinatura antiga e cancelar a nova.
2. A reconciliação trabalha com objetos desatualizados em memória.
3. Há uma corrida entre a reconciliação e a ação do usuário, que pode cancelar uma assinatura legítima.

Há também problemas médios de ruído de eventos, filas travadas e execução no Celery. **Recomendação: não commitar como está.** Corrigir os itens altos e os médios 5 e 9 primeiro.

## 2. Arquivos revisados

| Arquivo | Alterações revisadas |
|---|---|
| `backend/app/providers/asaas.py` | `_checkout_data`, `find_payment_by_reference`, `find_subscription_by_reference`, `list_subscription_charges` |
| `backend/app/providers/base.py` | Métodos padrão (`None` e `[]`) |
| `backend/app/services/payments.py` | `outcome_unknown`, `store_checkout`, `find_lost_charge`, `_recover_after_failure`, `create_checkout`, `reconcile` |
| `backend/app/services/subscriptions.py` | `find_lost_subscription`, `_matches`, `_drop_orphan`, `start`, `start_upgrade`, `reconcile` |
| `backend/app/services/maintenance.py` | `payments_reconcile_tick` |
| `backend/app/workers/tasks.py` e `celery_app.py` | Tarefa `payments.reconcile`, executada a cada 1800 s |
| `backend/tests/test_asaas.py` e `test_asaas_recovery.py` | API simulada e 6 testes novos |

Código vizinho conferido: `apply_status`, `apply_provider_payment`, `refresh_from_provider`, `apply_charge`, `_apply_pending_plan`, `apply_upgrade_status`, `_apply_upgrade`, `handle_asaas_webhook`, `core/db.py` (`expire_on_commit=False`) e `docker-compose.yml`.

## 3. Problemas encontrados

| # | Severidade | Problema | Local | Cenário de falha |
|---|---|---|---|---|
| P1 | **Alto** | A busca de assinatura por `externalReference` não filtra por status (ACTIVE) nem pela data de criação. Ela trata `live[0]` como a certa e cancela as demais como "duplicadas". A linha `Subscription` é única por usuário e reaproveitada, então a referência é sempre a mesma. | `providers/asaas.py:172-182`; `subscriptions.py:96-107`, `150-158` | 1. A assinatura anterior do usuário ficou INACTIVE ou EXPIRED no Asaas, sem ser removida. 2. Ele assina de novo e a resposta se perde. 3. A busca devolve a antiga e a nova. 4. O sistema pode adotar a antiga (checkout de fatura velha, assinatura local pendente para sempre) e **cancelar a nova**. |
| P2 | **Alto** | A reconciliação carrega até 200 registros e depois faz chamadas HTTP em sequência. Com `expire_on_commit=False`, o `with_for_update()` dentro de `apply_charge` e `apply_provider_payment` trava a linha, mas devolve o **objeto antigo** da memória (sem `populate_existing`). Afeta só o PostgreSQL. | `core/db.py:34`; `payments.py:344`; `subscriptions.py:792`, `813` | Um webhook aplica um upgrade durante a rodada. A reconciliação então: (a) reaplica um downgrade já cancelado; (b) cria a renovação com o valor antigo, o que gera `amount_mismatch` e **créditos do ciclo nunca liberados**; (c) sobrescreve os eventos com a lista antiga. |
| P3 | **Alto** | O laço de criações perdidas (`lost`) da reconciliação não trava nem recarrega a assinatura. O mesmo vale para a adoção de cobrança perdida de pacote. | `subscriptions.py:796-807`; `payments.py:356-363` | Enquanto a rodada roda, o usuário troca de plano: `start()` cancela S1 e cria S2. A reconciliação acha S2, compara com o registro antigo e **cancela S2**, que é a assinatura legítima. Nos pacotes: a reconciliação adota C1 depois de o usuário ter gerado C2. O Pix pago de C2 cai em `id_mismatch` e **o cliente não recebe créditos**. |
| P4 | Médio | Cobrança OVERDUE antiga (até 60 dias) aplicada fora de ordem muda `active` para `past_due`. Nada devolve o status para `active`, porque a cobrança paga mais nova já está registrada e é pulada. `list_subscription_charges` também não descarta cobranças removidas, que viram `rejected`. | `subscriptions.py:826-840`; `apply_charge:363`; `asaas.py` | Assinante em dia passa a ser tratado como inadimplente e é **bloqueado após a tolerância**. |
| P5 | Médio | `apply_status` grava um evento `status` a cada consulta, mesmo sem mudança. Os eventos têm limite de 50. Em casos de `amount_mismatch` ou `id_mismatch`, a reconciliação também gera auditoria a cada 30 min, e `updated_at` se renova, então o limite de 35 dias nunca chega. | `payments.py:268`, `344-367` | Um Pix ou boleto pendente perde em 1 a 3 dias o histórico `creating`/`created`/`recovered`. Um mismatch gera **auditoria infinita** e é consultado para sempre. |
| P6 | Médio | Registros `rejected` sem id em `create_failed`, inclusive recusas 4xx (que são certas), não mudam `updated_at` quando nada é encontrado. Eles ocupam sempre o topo da fila (`order_by(updated_at)`, `limit=200`). Na assinatura, os laços `lost` e `due` não têm idade máxima. | `payments.py:344-350`; `subscriptions.py:792-795` | Com 200 ou mais desses registros, **pagamentos pendentes reais nunca são reconciliados**. Assinaturas abandonadas são consultadas para sempre. |
| P7 | Médio | Um erro 4xx no GET feito depois de um POST bem-sucedido (`pixQrCode` ou `first_subscription_payment`) é tratado como "nada foi criado" (`uncertain=False`). | `payments.py:122-128`; `asaas.py:116-125` | Por exemplo, o QR Code ainda não está pronto: o usuário vê erro, embora a cobrança exista. A nova tentativa e a reconciliação recuperam depois, porque não olham o flag. |
| P8 | Médio | Uma assinatura órfã que ainda não aparecia na busca, por consistência eventual, nunca é cancelada depois. A reconciliação só procura registros sem `provider_subscription_id`. | `subscriptions.py:150-158`, `792` | S1 é criada com resposta perdida e não aparece na busca. O usuário escolhe outro plano e S2 é criada. **S1 continua ativa no Asaas, gerando cobranças mensais**; se paga, não libera créditos e exige estorno manual. |
| P9 | Médio | A tarefa roda na mesma fila (`default`) dos jobs de geração, com concorrência 2. Não tem trava, nem `soft_time_limit`, nem `expires`. Com `acks_late`, se passar do *visibility timeout* do Redis (1 h por padrão), a tarefa é entregue de novo. | `celery_app.py`; `docker-compose.yml:69` | Com o Asaas lento (cerca de 400 chamadas × 30 s), as rodadas se sobrepõem, ocupam os workers, **bloqueiam a geração de vídeos** e rodam em duplicidade, o que agrava P2 e P3. |
| P10 | Médio | Uma nova tentativa de upgrade depois de `create_failed` cria **outro** Payment com outra referência, sem procurar a cobrança anterior. A reconciliação depois adota a cobrança antiga, que se torna pagável. | `subscriptions.py:start_upgrade`; `payments.py:356-363` | O cliente pode pagar as duas. O upgrade é aplicado uma só vez e a cobrança antiga vira `stale`, com auditoria e **estorno manual**. Não há crédito em dobro. Além disso, um pacote recuperado continua `rejected` e sai da reconciliação: se o webhook se perder, ninguém o aplica. |
| P11 | Baixo | `limit=100` sem paginação em `list_subscription_charges`, e `first_subscription_payment` usa o limite padrão da API. A ordem da lista não é garantida. | `asaas.py` | Só tem efeito depois de anos de cobranças mensais. |
| P12 | Baixo | Exceções fora de `ProviderError`, como `IntegrityError` ou `KeyError`, derrubam a rodada inteira da reconciliação. | `payments.reconcile`, `subscriptions.reconcile` | Um registro problemático impede a reconciliação de todos os outros. |
| P13 | Baixo | Com Mercado Pago como provedor ativo, a reconciliação passa a consultar os pagamentos pendentes dele a cada 30 min. | `payments.reconcile` | É mudança de comportamento, embora funcional. O mock é ignorado corretamente. |
| P14 | Baixo | A cobrança recuperada não confere se o cliente (`customer`) no Asaas é o do usuário. A referência é o UUID local, então o risco prático é mínimo. | `find_lost_charge` | Defesa em profundidade. |
| P15 | Baixo | No mismatch, a nova tentativa com a mesma chave devolve o pagamento `rejected` sem mensagem clara. A cobrança divergente fica aberta no Asaas. | `payments.create_checkout` | Se o cliente pagar essa cobrança, o pagamento fica sem crédito, com auditoria (estorno manual). |

## 4. Riscos financeiros ainda existentes

1. **Cancelamento de assinatura legítima** (P1, P3), que causa perda de receita e problema com o cliente.
2. **Créditos de renovação não liberados** (P2), com o cliente pagando sem receber.
3. **Cobrança paga sem crédito**, que exige estorno manual (P3 em pacotes, P8, P10, P15).
4. **Assinante em dia bloqueado** por `past_due` indevido (P4).
5. **Assinatura órfã cobrando o cliente mensalmente** (P8).
6. Não há risco de **crédito em dobro**: liberação e retirada usam chaves idempotentes e isso foi confirmado.

## 5. Problemas de concorrência

- **P2, P3 e P9:** objetos desatualizados em memória, falta de trava por registro na reconciliação e rodadas sobrepostas sem trava.
- **Corretos:** `create_checkout` e `start()` travam o registro (`FOR UPDATE`) durante a consulta e a criação. Duas tentativas simultâneas do usuário ficam serializadas no PostgreSQL; a segunda recebe 409 ou o mesmo registro.
- **Não validado:** todos os testes rodam em SQLite, que ignora `FOR UPDATE`. Nada disso foi comprovado em PostgreSQL.

## 6. Testes que faltam

**Unitários, com a API simulada ampliada:**
- assinatura antiga INACTIVE ou EXPIRED com a mesma referência (P1);
- lista em ordem trocada e filtros `status`, `limit` e `offset`;
- busca vazia logo após o POST (consistência eventual, P8);
- erro 4xx no GET depois do POST (P7);
- cobranças removidas na lista da assinatura (P4);
- cobrança OVERDUE antiga fora de ordem (P4);
- mismatch repetido entre rodadas (P5);
- mais de 200 registros travados (P6);
- recuperação de upgrade e nova tentativa de upgrade (P10);
- exceção inesperada no meio da rodada (P12).

**Integração com PostgreSQL:**
- `FOR UPDATE` combinado com o cache de objetos da sessão (P2);
- reconciliação concorrente com `start()` e com webhook (P3);
- duas rodadas sobrepostas (P9).

**Homologação no Sandbox real:**
- o que `GET /subscriptions?externalReference` devolve de fato (status e ordem);
- quanto tempo uma cobrança leva para aparecer na busca depois do POST;
- se `GET /subscriptions/{id}/payments` inclui cobranças removidas;
- comportamento do `DELETE` repetido;
- notificações que o Asaas envia ao cliente;
- webhooks atrasados e fora de ordem.

**Observação:** os 6 testes novos são válidos para o que cobrem: resposta perdida com adoção imediata, nova tentativa sem POST extra, consulta fora do ar bloqueando a criação, webhook perdido, renovação aplicada uma vez e webhook atrasado. Porém a API simulada devolve a lista em ordem de inserção, ignora `status` e `limit` e nunca tem consistência eventual. Por isso passar nesses testes não prova o comportamento contra o Asaas real.

## 7. O que está correto e pode ser mantido

- Nunca criar sem consultar antes. Na nova tentativa, uma falha de consulta propaga o erro.
- `outcome_unknown`, que separa 4xx (recusado) de timeout e 5xx (incerto), com o ajuste de P7.
- `store_checkout` unificado e o evento `create_failed` com o flag `uncertain`.
- Conferência de valor em `find_lost_charge`, com conflito registrado na auditoria.
- `_matches` por valor e ciclo; `_drop_orphan` registrado na auditoria. Precisam dos filtros de P1.
- Créditos só via `apply_status` com pagamento confirmado na API, sem crédito ou estorno em dobro.
- `RECONCILE_MIN_AGE` de 10 min.
- O laço de cobranças pula status iguais.
- Métodos padrão em `base.py` que não afetam o mock.
- Registro no Celery Beat a cada 30 min e roteamento para a fila `default`, consumida pelo worker. Funciona após reinicialização, porque o agendamento persiste em `/data/work/celerybeat-schedule`.

**Compatibilidade.** A suíte inteira passou: 244 testes. Sem regressão detectada em:
- checkout de pacotes;
- assinaturas mensais e anuais;
- upgrade e downgrade;
- cancelamento;
- webhooks;
- estornos;
- extrato;
- auditoria.

Os riscos novos se concentram na reconciliação (P2 a P6, P9).

## 8. Classificação

| Severidade | Itens |
|---|---|
| Crítico | — |
| Alto | P1, P2, P3 |
| Médio | P4, P5, P6, P7, P8, P9, P10 |
| Baixo | P11, P12, P13, P14, P15 |

## 9. Recomendação

**Não está pronto para commit.** A recuperação imediata no checkout (E1/E2 sem a reconciliação) é segura, exceto pelo P1. A reconciliação (E3), do jeito que está, pode cancelar assinaturas legítimas e deixar de liberar créditos em produção.

**Corrigir antes do commit:**
1. **P1:** filtrar `status=ACTIVE` e pela data de criação; nunca cancelar "duplicadas" sem esses filtros.
2. **P2 e P3:** processar cada registro com trava e recarga (`with_for_update` + `populate_existing`, ou uma sessão por item) e conferir as condições de novo.
3. **P5:** gravar evento ou auditoria só quando algo mudar, e marcar os casos de mismatch para revisão.
4. **P9:** fila própria, trava, `soft_time_limit` e `expires`.

**Logo depois, com testes:** P4, P6, P7, P8 e P10.

**Antes de produção:** testes de concorrência em PostgreSQL e a homologação no Sandbox listada acima.

Nenhuma correção foi aplicada. Aguardo aprovação.
