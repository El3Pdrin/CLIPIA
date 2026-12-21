# CLIPIA — Documentação Mestre do Projeto

> **Documento para apresentação ao sócio** — negócio, produto, tecnologia, financeiro, integrações e pendências.

| Campo | Informação |
|---|---|
| **Produto** | CLIPIA |
| **Descrição curta** | Plataforma online (SaaS) que usa inteligência artificial para criar e editar vídeos: cortes curtos a partir de vídeos longos, vídeos narrados com imagens e animação por IA e produção completa de vídeos para canais do YouTube |
| **Categoria** | SaaS B2C/B2B de criação de conteúdo com IA (creator economy), cobrado por assinatura mensal/anual e créditos |
| **Objetivo deste documento** | Permitir que alguém que nunca acompanhou o desenvolvimento entenda o CLIPIA de ponta a ponta, com cada afirmação rastreável ao código |
| **Data da documentação** | 21/12/2026 |
| **Estado atual** | Produto funcional em ambiente de desenvolvimento e testes automatizados; **ainda não lançado**. Integrações reais (IA e pagamentos) estão implementadas no código, mas **nenhuma foi validada com credenciais reais**; a infraestrutura de produção ainda não foi executada de ponta a ponta |
| **Último commit publicado** | `b8af120` (19/12/2026) — "Integra a animação real pela Runway (Gen-4 Turbo) como adicional por segundo animado" — branch `master`, 30 commits no total |
| **Observação** | Várias funcionalidades e benefícios de plano estão marcados no próprio código como "pendentes / em breve". Este documento distingue com rigor o que está pronto, o que está implementado mas não validado e o que é apenas planejado |

### Legenda de estados usada em todo o documento

| Estado | Significado |
|---|---|
| ✅ **Implementado e funcional** | Código pronto e coberto por testes automatizados; não depende de serviço externo pago, ou funciona em modo local |
| 🟡 **Implementado, não validado em ambiente real** | Código real pronto e testado com respostas simuladas; nunca foi executado contra o serviço real (chave real, cobrança real, servidor real) |
| 🟠 **Parcialmente implementado** | Parte existe; parte falta |
| ⚪ **Simulado (mock)** | Comportamento de demonstração, sem o serviço real |
| 🔵 **Planejado** | Só existe como plano, texto "em breve" ou orçamento |
| 🔴 **Bloqueado por dependência externa** | Exige conta, chave, pagamento a fornecedor ou aprovação de terceiros |
| ⚫ **Descontinuado / substituído** | Mantido apenas por compatibilidade |

---

## Sumário

1. [Visão geral do CLIPIA](#1-visão-geral-do-clipia)
2. [Produto e funcionalidades](#2-produto-e-funcionalidades)
3. [Experiência do usuário e fluxos](#3-experiência-do-usuário-e-fluxos)
4. [Modelo de negócio e monetização](#4-modelo-de-negócio-e-monetização)
5. [Planos e preços](#5-planos-e-preços)
6. [Sistema de créditos](#6-sistema-de-créditos)
7. [Inteligência artificial e provedores](#7-inteligência-artificial-e-provedores)
8. [Integração de pagamentos](#8-integração-de-pagamentos)
9. [Arquitetura e tecnologias](#9-arquitetura-e-tecnologias)
10. [Banco de dados](#10-banco-de-dados)
11. [Segurança e confiabilidade](#11-segurança-e-confiabilidade)
12. [Testes e qualidade](#12-testes-e-qualidade)
13. [Infraestrutura e publicação](#13-infraestrutura-e-publicação)
14. [Estado atual do desenvolvimento](#14-estado-atual-do-desenvolvimento)
15. [Problemas conhecidos e limitações](#15-problemas-conhecidos-e-limitações)
16. [Roadmap e próximas etapas](#16-roadmap-e-próximas-etapas)
17. [Decisões importantes do projeto](#17-decisões-importantes-do-projeto)
18. [Glossário](#18-glossário)
19. [Conclusão executiva para o sócio](#19-conclusão-executiva-para-o-sócio)
20. [Referências e rastreabilidade](#20-referências-e-rastreabilidade)

---

## 1. Visão geral do CLIPIA

### 1.1 O que é

O CLIPIA é um site (acessado pelo navegador, sem instalação) onde criadores de conteúdo produzem vídeos com ajuda de inteligência artificial. Ele reúne em um só lugar três "fábricas" de vídeo:

1. **AI Clips** — o usuário envia um vídeo longo (live, podcast, aula) ou cola um link do YouTube/Twitch; a IA transcreve a fala, identifica os melhores momentos e gera cortes curtos verticais com legenda animada palavra a palavra, prontos para TikTok, Reels e Shorts.
2. **AI Video 3D (histórias)** — o usuário descreve uma ideia; a IA escreve o roteiro em cenas, gera uma imagem para cada cena (podendo usar personagens próprios com foto de referência), narra com voz sintética e monta o vídeo. Cenas escolhidas podem ser **animadas por IA** (a imagem ganha movimento real).
3. **Estúdio YouTube** — um ambiente completo para canais: busca de ideias com dados do YouTube, roteiro, cenas, narração, trilha, thumbnail, títulos/descrição/tags, montagem do vídeo, publicação agendada no canal do usuário (sempre com confirmação explícita), análise de desempenho e produção em lote.

Em volta disso existem: projetos e biblioteca de arquivos, personagens personalizados, comunidade (rede social interna) e bate-papo, carteira de créditos, assinaturas, notificações e um painel administrativo completo.

### 1.2 Problema que resolve

Produzir vídeo é caro e demorado: exige roteirista, editor, narrador, designer de thumbnail e alguém para cortar trechos de lives. Criadores pequenos e médios não têm essa equipe; agências gastam horas em tarefas repetitivas. O CLIPIA automatiza essas etapas e cobra apenas pelo que é efetivamente gerado.

### 1.3 Público-alvo

- Criadores de conteúdo (YouTubers, streamers, podcasters) que querem cortes e vídeos com menos trabalho.
- Canais "dark"/faceless do YouTube (vídeos narrados com imagens, sem aparecer).
- Pequenas empresas e profissionais que precisam de vídeos curtos para redes sociais.
- Agências que produzem para vários clientes (o plano Agency existe, mas os recursos de equipe ainda são **planejados**).

### 1.4 Proposta de valor

- **Tudo em um**: cortes, vídeos narrados e produção para YouTube no mesmo lugar e com a mesma carteira de créditos.
- **Preço transparente**: todo custo é mostrado e confirmado **antes** de gerar; falhas técnicas são **reembolsadas integralmente**.
- **Em português**, com pagamento brasileiro (Pix, boleto e cartão via Asaas).
- **Controle do usuário**: nada é publicado no YouTube sem confirmação explícita.

### 1.5 Como o usuário utiliza

1. Cria a conta (e-mail e senha) e confirma o e-mail → recebe 30 créditos de boas-vindas.
2. Assina um plano (Creator, Pro, Studio ou Agency) que entrega créditos todo mês; pode comprar pacotes extras.
3. Escolhe a ferramenta, configura, vê o orçamento em créditos e confirma.
4. Acompanha o progresso; ao final baixa o vídeo, edita ou publica.

### 1.6 Diferenciais identificados no código

- Legenda karaokê palavra a palavra nos cortes (tempos por palavra da transcrição).
- Personagens com foto de referência mantendo consistência visual entre cenas.
- Animação por IA **opcional por cena**, cobrada por segundo, com reaproveitamento do que já foi pago em caso de falha.
- Publicação no YouTube com revisão e "impressão digital" dos dados confirmados (qualquer edição exige nova confirmação).
- Sistema financeiro robusto: reserva → captura → reembolso, idempotência e reconciliação automática com o gateway.

### 1.7 Potencial comercial

O mercado de ferramentas de vídeo com IA é amplo e em crescimento; o CLIPIA combina três produtos que normalmente são vendidos separadamente. **Não há no repositório estudo de mercado, projeção de receita, número de usuários ou validação comercial** — "Não confirmado no código ou na documentação disponível." A avaliação de potencial depende de validação com clientes reais após o lançamento.

---

## 2. Produto e funcionalidades

### 2.1 Tabela-resumo

| Funcionalidade | Descrição | Estado atual | Observações |
|---|---|---|---|
| Cadastro, login e recuperação de senha | E-mail + senha, confirmação de e-mail, redefinição por e-mail | ✅ (envio de e-mail real 🟡) | E-mail depende de SMTP configurado; sem SMTP fora de produção vai só para o log |
| Dashboard | Resumo de saldo, projetos, ideias e notificações | ✅ | — |
| AI Clips — upload | Envio de vídeo (mp4/mov/webm/mkv, até 2 GB e 180 min) | ✅ código / 🟡 render real | Render exige FFmpeg real, nunca executado nos testes |
| AI Clips — importação YouTube/Twitch | Importa vídeo público por link (yt-dlp) | 🟡 | Desligada por padrão; risco de bloqueio e de termos de uso do YouTube |
| AI Clips — cortes automáticos | Transcrição (Deepgram) + escolha de momentos (Claude) + render | 🟡 | Real implementado; nunca rodou com chaves reais |
| AI Clips — edição de corte | Ajuste de início/fim e enquadramento horizontal + novo render | ✅ / 🟡 render | Só o trim é cobrado (1 crédito) |
| AI Video 3D — roteiro | Roteiro em cenas pela IA, editável | 🟡 | 5 gerações gratuitas por projeto |
| AI Video 3D — geração | Imagens (Nano Banana), narração (Polly), render | 🟡 | Real implementado, não validado |
| AI Video 3D — "Animar com IA" por cena | Animação Runway Gen-4 Turbo, 6 créditos/s | 🟡 | Commit mais recente (b8af120); sem teste com chave real |
| Edições do vídeo 3D | Trocar imagem de cena, texto, legenda, música | ✅ / 🟡 | Troca de cena 5 créditos; texto/legenda/música 0 |
| Personagens personalizados | Nome, traços, voz e foto de referência | ✅ | Aviso de direitos de imagem na tela |
| Estúdio YouTube — Ideias | Busca com YouTube Data API, índice de oportunidade, análise por IA | 🟡 / 🔴 | Exige credenciais Google |
| Estúdio YouTube — Moldes e Estilos | Presets visuais por canal; estilos com análise por IA | ✅ / 🟡 | — |
| Estúdio YouTube — Produção | Roteiro, cenas (imagem / vídeo animado / upload), narração, trilha, render, thumbnail, metadados | 🟡 | Transições "glitch/whip pan" viram fade simples |
| Estúdio YouTube — Produção automática | Gera tudo em sequência com custo confirmado | 🟡 | Força cenas de imagem (sem animação) |
| Estúdio YouTube — Lote | Várias produções automáticas em fila | 🟡 | Limitação de funcionalidade a plano não aplicada (ver §5) |
| Estúdio YouTube — Publicação | Upload agendado ao canal com confirmação explícita | 🟡 / 🔴 | Exige OAuth Google; app não auditado pelo Google publica como privado |
| Estúdio YouTube — Analytics | Métricas reais da YouTube Analytics API | 🟡 / 🔴 | Exige OAuth Google |
| Calendário | Visão mensal das publicações | ✅ | Sem endpoint próprio |
| Comunidade | Feed, posts, curtidas, comentários, seguir, denúncias | ✅ | — |
| Bate-papo | Salas, mensagens, anexos, reações, tempo real via WebSocket | ✅ | Tempo real entre servidores exige Redis |
| Projetos, Biblioteca e Histórico | Lista de projetos, arquivos gerados, jobs e pagamentos | ✅ | — |
| Carteira de créditos | Saldo, reservado, extrato filtrável | ✅ | — |
| Assinaturas | Planos mensal/anual, upgrade proporcional, downgrade agendado, cancelamento | 🟡 | Asaas nunca homologado em Sandbox real |
| Pacotes de créditos | 4 pacotes avulsos (exige assinatura ativa) | 🟡 | — |
| Notificações e alertas | Central, preferências, alertas de saldo 20/10/0% | ✅ | — |
| Painel administrativo | Usuários, jobs, pagamentos, finanças, custos, provedores, preços, moderação, auditoria | ✅ | Primeiro admin é promovido por SQL manual |
| AI Video Factory | Produção de vídeo de ponta a ponta "fábrica" | 🔵 | Só existe cálculo de orçamento (`POST /credits/factory-quote`); menu mostra "Em breve" |
| Tradução de legendas / legendas personalizadas | Preços existem | 🔵 | Comentário no código: "recurso ainda não disponível" |

### 2.2 Detalhamento por funcionalidade

#### Cadastro e autenticação
1. **O que faz:** cria conta, faz login/logout, confirma e-mail, recupera e troca senha.
2. **Para o usuário:** telas `/cadastro`, `/login`, `/confirmar-email`, `/recuperar-senha`, `/redefinir-senha` e `/app/configuracoes`.
3. **Técnica:** `backend/app/api/auth.py`; senha com bcrypt (12 rounds); sessão por token JWT guardado **somente** em cookie httpOnly; revogação por `token_version` (logout, troca e redefinição de senha invalidam sessões); limite de tentativas de login por conta e por IP; reset por token aleatório (hash SHA-256, validade 1 h).
4. **Estado:** ✅ (testes `test_auth.py`, `test_auth_security.py`). Envio real de e-mail 🟡 (SMTP obrigatório em produção, não testado com servidor real).
5. **Limitações:** sem login social para entrar na plataforma, sem 2FA, sem refresh token (sessão de 24 h); o login não exige e-mail confirmado — a confirmação libera apenas os créditos de boas-vindas.

#### Dashboard
Resumo (`/app`) com dados do usuário, estatísticas, saldo, projetos recentes, ideias e notificações (`GET /users/me/stats`, `/credits/wallet`, `/projects`, `/youtube/ideas`, `/notifications`). ✅.

#### AI Clips (upload, importação, cortes, edição)
1. **O que faz:** transforma um vídeo longo em vários cortes curtos com legenda.
2. **Para o usuário:** em `/app/clips` envia o arquivo ou cola o link, escolhe quantidade de cortes, duração mínima/máxima, proporção e estilo de legenda, vê o orçamento e confirma; depois pode ajustar cada corte e renderizar de novo.
3. **Técnica:** `backend/app/services/clips.py` — upload com verificação de assinatura do arquivo e ffprobe; importação por `services/media_import.py` + `providers/media_import.py` (yt-dlp, só conteúdo público/não listado, recusa playlist, live, +18, DRM, membros; usuário declara ter direitos). Job `clips_process`: transcrição (Deepgram, que antes extrai o áudio com FFmpeg) → detecção de momentos (Claude) → corte, recorte para a proporção e legenda karaokê (`ffmpeg.write_ass_karaoke`) → cobrança final pelos cortes realmente gerados, devolvendo a diferença reservada.
4. **Estado:** código real 🟡. Sem FFmpeg, em modo de demonstração grava um "manifesto" JSON em vez de vídeo; em modo real recusa antes de cobrar.
5. **Limitações:** render FFmpeg real nunca executado em teste; importação por link desligada por padrão (`MEDIA_IMPORT_PROVIDER`), sujeita a bloqueio do YouTube em servidores de datacenter e a risco jurídico (termos de uso do YouTube — `docs/DEPLOY.md`); Deepgram tem limite de 10 min de processamento por requisição.

#### AI Video 3D (histórias) e "Animar com IA"
1. **O que faz:** vídeo narrado a partir de uma ideia, com imagens por cena e animação opcional.
2. **Para o usuário:** em `/app/stories` cria a história, gera o roteiro (ou escreve), edita cenas (título, narração, descrição visual, duração, personagens) e marca **"Animar com IA"** nas cenas desejadas; o editor mostra segundos animados e créditos adicionais. O botão de gerar fica bloqueado enquanto houver alterações não salvas.
3. **Técnica:** `backend/app/services/stories.py` + `services/animation.py`. Imagem por cena via Gemini (até 4 personagens de referência); narração Polly (reaproveitada se o texto não mudou); animação Runway somente nas cenas marcadas (2 a 10 s por cena; se a cena for mais longa, o último quadro fica congelado); demais cenas recebem zoom suave; render `ffmpeg.render_story`. Segmentos de animação pagos ficam guardados ocultos (7 dias) e são reaproveitados ou retomados após falha; se o job falha, o usuário é reembolsado e a próxima tentativa não paga a Runway de novo.
4. **Estado:** 🟡 — implementado e testado com Runway/Gemini/Polly simulados (`tests/test_animation_runway.py`).
5. **Limitações:** só o modelo `gen4_turbo`; proporções 16:9, 9:16 e 1:1; recusa por regras de conteúdo da Runway é cobrada pelo fornecedor (o CLIPIA reembolsa o usuário e bloqueia novas animações após 3 recusas em 24 h); render real nunca executado.

#### Personagens personalizados
Cadastro em `/app/personagens` com nome, descrição, traços visuais, voz e foto de referência (até 10 MB, redimensionada para 1536 px; a foto antiga só é apagada depois que a nova é salva). Usados no 3D e no Estúdio YouTube (`services/characters.py`). ✅. Aviso de direitos de imagem em `frontend/app/app/personagens/page.tsx`. Anunciado como benefício do plano Pro, mas **não há bloqueio por plano** (ver §5).

#### Estúdio YouTube
- **Visão geral, Canais:** conexão OAuth com Google (tokens criptografados), sincronização. 🔴 sem credenciais Google.
- **Caçador de Ideias:** YouTube Data API (cache de 6 h, cotas global e por usuário), "Índice de Oportunidade"; análise de vídeo de referência por IA (5 créditos). 🟡/🔴.
- **Moldes:** presets de legenda, logo, marca d'água por canal. ✅.
- **Estilos de edição:** catálogo fixo + estilos personalizados analisados por IA (8 créditos). 🟡.
- **Produção (`/app/youtube/produzir/[id]`):** briefing → roteiro (10 créditos) e ferramentas de roteiro (2) → cenas do tipo imagem (4), **vídeo** (imagem 4 + 6 créditos por segundo animado, pelos segundos da narração até 10 s) ou upload de imagem própria (grátis) → narração (2 créditos/min) → trilha → render (5 créditos/min) → thumbnail (4) → títulos, descrição e tags (3). Arquivo: `services/youtube_production.py`. 🟡.
- **Produção automática:** tudo em sequência, só cenas de imagem. 🟡.
- **Lote (`/app/youtube/lote`):** cada item é uma produção automática com reserva própria; falha de um item não interrompe os outros. 🟡.
- **Fila de publicação:** upload resumível, agendamento, cota diária; só envia após confirmação com "impressão digital" dos dados revisados. Publicar **não consome créditos**. 🟡/🔴.
- **Analytics:** dados reais da Analytics API (sem estimativas); receita só com escopo monetário. 🟡/🔴.

#### Comunidade e bate-papo
- **Comunidade** (`/app/comunidade`): categorias, feed, posts de vídeos gerados, curtidas, comentários com respostas, compartilhamentos, seguir perfis, denúncias e moderação pelo admin. ✅ (`test_community.py`).
- **Bate-papo** (`/app/chat`): salas, mensagens com resposta, edição e exclusão, reações, anexos (imagem até 10 MB, vídeo até 50 MB, até 4), pré-visualização de links protegida contra acesso à rede interna, bloqueio de usuários, denúncias; tempo real por WebSocket (`/api/v1/chat/ws`). ✅ (`test_chat.py`). Não aparece no menu lateral (acesso pela rota).

#### Projetos, biblioteca e histórico
`/app/projetos`, `/app/biblioteca`, `/app/historico` — lista de projetos (exclusão lógica, removidos de vez após 7 dias), arquivos gerados (com selo "demonstração" quando simulados), histórico de jobs e pagamentos. ✅.

#### Carteira, assinaturas e pacotes
`/app/creditos` — barra de uso, painel de assinatura (assinar, trocar plano, cancelar), compra de pacotes (só com assinatura ativa), extrato. Pagamento por Pix (QR e copia-e-cola), boleto e cartão (página do Asaas). Detalhes em §4–§8. 🟡.

#### Notificações e alertas
`/app/notificacoes` — central, marcar como lida, preferências por tipo; alertas automáticos de saldo em 20%, 10% e 0% dos créditos mensais (uma vez por ciclo, só assinantes); notificação em tempo real pelo WebSocket. ✅ (`test_notifications.py`, `test_credit_alerts.py`).

#### Painel administrativo
`/admin` (29 endpoints, todos exigem papel `admin`): usuários (bloquear, ajustar créditos), jobs (detalhe, reembolso manual de falha técnica), incidentes, pagamentos e fila de reconciliação manual, financeiro e monitor do worker de cobrança, custos por tipo de job, provedores (ligar/desligar, opções, custo por unidade), preços (editar valores, planos, pacotes, tabela de custo de modelos), avisos, moderação, métricas, assinaturas, auditoria. Toda alteração de preço exige motivo e é auditada. ✅ (`test_admin.py`, `test_admin_phase9.py`).

---

## 3. Experiência do usuário e fluxos

### 3.1 Cadastro e entrada
1. Usuário acessa `/cadastro`, informa e-mail e senha (8 a 128 caracteres) e aceita os termos.
2. Recebe e-mail de confirmação (link válido 48 h).
3. Ao confirmar, ganha **30 créditos de boas-vindas** — uma única vez por e-mail (o sistema ignora variações como `nome+1@` e pontos do Gmail).
4. Faz login; a sessão fica em cookie seguro por 24 h.

### 3.2 Criação de projeto
Em "Criar", escolhe AI Clips, AI Video 3D ou Estúdio YouTube (AI Video Factory aparece como "Em breve"). O projeto guarda configurações, cenas, arquivos e histórico de jobs.

### 3.3 Envio de vídeo e geração de clipes (exemplo)
> Maria envia uma live horizontal de **30 minutos** e pede **5 cortes** verticais (9:16) de até 60 s, com legenda.
>
> Orçamento pelos padrões atuais (`pricing.clips_breakdown`, ver §6.6):
>
> | Item | Cálculo | Créditos |
> |---|---|---|
> | Análise do vídeo-fonte | 30 min × 2 | 60 |
> | Geração dos cortes | 5 × 2 | 10 |
> | Legendas (pior caso: 5 × 60 s = 5 min) | 5 × 1 | 5 |
> | Redimensionamento 16:9 → 9:16 | 5 × 1 | 5 |
> | Exportação simples | — | 0 |
> | **Reserva** | | **80** |
>
> Se os 5 cortes gerados somarem 3 min 20 s (4 min arredondados), a legenda custa 4 e a cobrança final é **79**; 1 crédito volta ao saldo.
>
> Se a transcrição falhar por erro do fornecedor, todos os créditos voltam e os arquivos parciais são descartados.

### 3.4 Criação de vídeo 3D e seleção de cenas para animação (exemplo)
> João cria uma história de **60 s** com 6 cenas de 10 s. Marca "Animar com IA" em 2 cenas.
>
> - Base da história (tabela): **30 créditos**.
> - Animação: 2 cenas × 10 s × 6 créditos = **120 créditos**.
> - Total mostrado e reservado: **150 créditos**.
>
> Se a geração falhar no meio, os 150 créditos voltam; a animação que já tinha sido paga à Runway fica guardada e a próxima tentativa a reaproveita sem nova cobrança ao fornecedor. Desmarcar e marcar de novo uma cena que já foi animada também reaproveita a animação.

### 3.5 Criação de conteúdo para YouTube (exemplo)
> Um canal cria um vídeo de ~8 min com 12 cenas de imagem e 1 cena "vídeo" de 8 s.
>
> Itens cobrados (padrões): roteiro 10; 13 imagens × 4 = 52; animação da cena vídeo 8 s × 6 = 48; narração 2/min; render 5/min; thumbnail 4; metadados 3. O orçamento detalhado é exibido antes de confirmar. Publicar no canal é gratuito e exige confirmação explícita.

### 3.6 Consumo de créditos
Todo job pago segue: **orçamento → confirmação → reserva → execução → captura (cobrança) ou reembolso**. O usuário vê saldo disponível e reservado na carteira e cada movimento no extrato.

### 3.7 Compra de créditos
Somente assinantes (assinatura ativa ou em atraso) podem comprar pacotes. Escolhe o pacote → informa CPF/CNPJ → escolhe Pix, boleto ou cartão → paga no Asaas. **Créditos só entram após confirmação do pagamento pelo gateway** (nunca apenas por voltar à página de sucesso).

### 3.8 Assinatura de planos
Escolhe plano e ciclo (mensal ou anual com 15% de desconto) → paga → créditos do ciclo são liberados (no anual, 1/12 por mês). Upgrade cobra a diferença proporcional (mínimo R$ 5,00) e libera créditos proporcionais após pagamento; downgrade vale na próxima cobrança; cancelamento mantém o plano até o fim do período.

### 3.9 Reembolso e tratamento de falhas

| Situação | O que acontece |
|---|---|
| Falha técnica, erro do fornecedor de IA, falha de render/armazenamento, tempo esgotado, servidor caído | **Reembolso integral** automático; arquivos parciais descartados; cenas voltam ao estado anterior |
| Erro de entrada do usuário (ex.: conteúdo inválido) | Créditos **cobrados** (`refund_status = denied`) |
| Resultado que chega depois do job encerrado | Descartado (não é entregue de graça) |
| Pagamento estornado / chargeback | Créditos concedidos por aquele pagamento são retirados; se o saldo não cobrir, o déficit é registrado e auditado |
| Cobrança duplicada comprovada | Estorno automático no Asaas (boleto ou falha vão para fila manual) |

Política formal de reembolso em dinheiro ao cliente (fora duplicidade/chargeback): **Não confirmado no código ou na documentação disponível.**

---

## 4. Modelo de negócio e monetização

### 4.1 Como o CLIPIA gera receita
1. **Assinaturas** mensais ou anuais (4 planos pagos) — fonte principal; entregam créditos recorrentes.
2. **Pacotes de créditos avulsos** — vendidos apenas a assinantes.
3. Não há anúncios, comissões ou marketplace no código.

### 4.2 Lógica de cobrança por funcionalidade
Cada ação tem um preço em **créditos** (tabela em §6.6). Algumas são fixas (ex.: thumbnail 4), outras proporcionais (por minuto de vídeo, por corte, por segundo animado). O Vídeo 3D pode usar dois modos:
- **"table" (padrão atual):** preço fixo por duração (30 s, 60 s, 120 s, 300 s) + adicional de animação.
- **"variable":** preço calculado pelo custo real dos fornecedores e pela margem alvo (60%), cobrando o máximo na reserva e devolvendo a diferença. **Só funciona se o admin cadastrar a tabela de custos dos modelos** — hoje vem vazia, então o modo efetivo é "table".

### 4.3 Créditos reservados, usados, expirados e reembolsados
- **Reservado:** separado do saldo quando o job começa.
- **Usado:** capturado ao final (nunca acima do reservado).
- **Devolvido:** diferença não usada (cortes a menos, custo real menor) ou falha técnica.
- **Expirado:** por padrão **nenhum crédito expira** (todas as validades configuradas como 0). O mecanismo de expiração por lote existe e pode ser ativado pelo admin.

### 4.4 Alertas de saldo
Assinantes recebem aviso ao atingir 20%, 10% e 0% dos créditos mensais do plano, uma vez por ciclo.

### 4.5 Fonte e natureza dos preços

| Tipo | Onde está | Observação |
|---|---|---|
| **Preço padrão** | `backend/app/core/config.py` (variáveis `PRICE_*`, `PLANS_JSON`, `PACKAGES_JSON`, `FREE_PLAN_JSON`) | Valores usados se nada for alterado |
| **Preço configurado** | Variáveis de ambiente (`backend/.env.example` repete os padrões) e sobreposições do admin gravadas na tabela `app_settings` | O admin pode alterar sem novo deploy |
| **Preço provisório** | Comentário em `config.py`: "Créditos (preço e consumo provisórios, configuráveis)" | **Todos os preços em créditos são oficialmente provisórios** |
| **Preço apresentado ao usuário** | `GET /credits/pricing`, `/subscriptions/plans`, `/credits/packages` e orçamentos (`/quote`) | Todas as telas leem do backend (commit `c98b603`) |

**Margem de lucro:** o código define apenas uma **meta** (`TARGET_MARGIN_PERCENT = 60`) usada no modo variável e no relatório financeiro. A margem real não pode ser calculada hoje porque os custos reais dos fornecedores nunca foram medidos e o câmbio (`USD_BRL_RATE`) vem 0 por padrão.

---

## 5. Planos e preços

### 5.1 Planos (fonte: `PLANS_JSON` e `FREE_PLAN_JSON` em `backend/app/core/config.py`)

| Plano | Mensal | Anual | Desconto anual | Créditos/mês | Benefícios disponíveis | Benefícios "em breve" (pending) | Ciclo | Estado |
|---|---|---|---|---|---|---|---|---|
| **Gratuito** | R$ 0 | — | — | 0 (30 de boas-vindas, uma vez) | Comunidade, AI Clips, Meus Projetos e Biblioteca | Limites de geração do plano gratuito; marca d'água nas exportações | — | 🟠 limites não implementados |
| **Creator** | R$ 29,90 | R$ 304,98 | 15% | 120 (acumulam) | AI Clips, AI Video 3D, roteiros/títulos/descrições com IA, thumbnails com IA, Estúdio YouTube, Projetos/Biblioteca/Comunidade | Limites de uso do AI Video 3D por plano | Mensal ou anual | 🟡 |
| **Pro** ⭐ recomendado | R$ 59,90 | R$ 610,98 | 15% | 300 | Tudo do Creator + Personagens personalizados + Produções em Lote | AI Video Factory, mais gerações simultâneas, exportações sem marca d'água, templates avançados | Mensal ou anual | 🟡 |
| **Studio** | R$ 119,90 | R$ 1.222,98 | 15% | 700 | Tudo do Pro | Maior simultaneidade, maior armazenamento, processamento prioritário, recursos avançados | Mensal ou anual | 🟡 |
| **Agency** | R$ 249,90 | R$ 2.548,98 | 15% | 1.600 | Tudo do Studio | Espaço para equipes, gestão de clientes, armazenamento ampliado, suporte prioritário, relatórios | Mensal ou anual | 🟡 |

No plano anual os créditos são liberados em 1/12 por mês (não de uma vez).

### 5.2 Os benefícios estão protegidos no backend?

**Não, hoje não.** Esta é uma das constatações mais importantes do documento:

- A chave `PLAN_ACCESS_ENFORCED` vem com valor **0** (`config.py:174`): **nenhuma restrição por plano é aplicada** — qualquer usuário, mesmo sem plano, acessa todas as ferramentas (pagando créditos).
- Mesmo ativando, os quatro planos padrão não têm lista de ferramentas e são tratados como "legados com acesso total" (`services/entitlements.py`, `pricing.LEGACY_PLAN_IDS`). Ou seja, **Personagens e Lote não são exclusivos do Pro na prática**.
- Limites de geração, marca d'água, simultaneidade e armazenamento por plano: **não implementados** (todos "pending").
- O que existe de fato: diferença de **preço e créditos** entre planos; pacotes avulsos exigem assinatura (`ADDON_REQUIRES_SUBSCRIPTION = 1`); tolerância de 3 dias para pagamento atrasado (só com o controle ligado).
- O mecanismo de permissões por plano **está implementado** (`entitlements.check_job`, `require_tool`, testes em `test_plan_access.py`); falta a decisão comercial de quais ferramentas cada plano libera e ligar a chave.

O documento interno `PLANO_MESTRE_FINALIZACAO_CLIPIA.md` menciona uma possível reestruturação em 4 planos por produto (Clips / 3D / YouTube / All Access); **isso não existe no código** e é apenas proposta.

### 5.3 Pacotes de créditos (fonte: `PACKAGES_JSON`)

| Pacote | Créditos | Preço | R$ por crédito |
|---|---|---|---|
| Pequeno | 100 | R$ 24,90 | 0,249 |
| Médio | 250 | R$ 54,90 | ~0,220 |
| Grande | 600 | R$ 119,90 | ~0,200 |
| Premium | 1.500 | R$ 249,90 | ~0,167 |

Há ainda um "pacote base de referência" (30 créditos por R$ 5,00) usado só como referência comercial — **não é vendido**.

### 5.4 Valor do crédito em reais
Não existe valor oficial único. Para cálculo de custo/margem, o sistema usa a **menor receita por crédito** entre planos e pacotes — pelos padrões, o Agency anual: R$ 2.548,98 ÷ 12 ÷ 1.600 ≈ **R$ 0,133 por crédito**. O admin pode fixar outro valor.

---

## 6. Sistema de créditos

O crédito é a "moeda interna" do CLIPIA. O sistema funciona como um **livro-razão contábil**: o saldo nunca é simplesmente sobrescrito; cada movimento fica registrado e não pode ser alterado.

### 6.1 Armazenamento (`backend/app/models.py`, `services/credits.py`)

| Tabela | Função |
|---|---|
| `credit_wallets` | Carteira do usuário: `balance` (disponível) e `reserved` (reservado); o banco impede valores negativos (CHECK ≥ 0) |
| `credit_transactions` | Extrato imutável: tipo, valor, saldo após, reservado após, chave de idempotência (única), vínculos com job, pagamento, reserva e admin; marca `is_test` |
| `credit_reservations` | Uma reserva por job: reservado, confirmado, liberado ou reembolsado; guarda de quais lotes saiu |
| `credit_lots` | "Lotes" de crédito por origem (boas-vindas, assinatura, pacote, admin, reembolso, legado), com quantidade restante e validade; a soma dos lotes restantes é igual ao saldo |

### 6.2 Reserva
Ao criar um job pago (`services/jobs.py:create_job`), o sistema, **na mesma transação**, cria o job e reserva os créditos com uma atualização condicional (`saldo >= valor`). Sem saldo, retorna erro 402 e nada é criado. Os lotes são consumidos do que vence primeiro para o que não vence.

### 6.3 Consumo (captura)
Ao terminar com sucesso, `credits.capture` cobra o valor final — **nunca acima do reservado**. Se o valor real for menor (menos cortes, custo real menor no modo variável), a diferença volta ao saldo como lançamento de liberação.

### 6.4 Reembolso
`credits.refund` devolve 100% da reserva e é idempotente (chave `job:{id}:refund`): mesmo que o sistema tente reembolsar duas vezes, só um reembolso acontece. Regras de quando reembolsar em §3.9.

### 6.5 Validade
`WELCOME_CREDITS_VALID_DAYS`, `ADDON_CREDITS_VALID_DAYS` e `SUBSCRIPTION_CREDITS_EXPIRE_DAYS_AFTER_END` vêm com **0 = não expiram**. Uma tarefa de hora em hora (`credits.lots_tick`) aplica expirações se o admin configurar prazos.

### 6.6 Tabela completa de preços em créditos (padrões de `backend/app/core/config.py`)

Todos editáveis no admin (`services/pricing.py:EDITABLE`), exceto onde indicado, e todos marcados como **provisórios** no código.

| Área | Chave | Créditos | Observação |
|---|---|---|---|
| Vídeo 3D | `PRICE_STORY_30S` / `60S` / `120S` / `300S` | 18 / 30 / 55 / 125 | Modo "table" |
| Vídeo 3D e YouTube | `PRICE_ANIMATION_PER_SECOND` | 6 por segundo animado | 2 a 10 s por cena (arredondado para cima). Ausente do `.env.example` (vale o padrão do código) |
| Vídeo 3D | `FREE_SCRIPT_GENERATIONS_PER_PROJECT` | 5 roteiros grátis por projeto | — |
| Edições 3D | `PRICE_SCENE_CHANGE` | 5 | Troca de imagem de cena |
| Edições 3D | `PRICE_TEXT_EDIT` / `CAPTION_EDIT` / `MUSIC_EDIT` | 0 / 0 / 0 | Apenas novo render |
| AI Clips | `PRICE_CLIPS_PER_SOURCE_MINUTE` | 2 por minuto do vídeo-fonte | — |
| AI Clips | `PRICE_CLIPS_MINIMUM` | 0 | Mínimo da análise |
| AI Clips | `PRICE_CLIPS_PER_CUT` | 2 por corte | — |
| AI Clips | `PRICE_CLIPS_CAPTIONS_PER_MINUTE` | 1 por minuto de corte | — |
| AI Clips | `PRICE_CLIPS_RESIZE_PER_CUT` | 1 por corte | Só quando muda a proporção |
| AI Clips | `PRICE_CLIP_RERENDER_TRIM` | 1 | Edição de corte |
| AI Clips | `PRICE_CLIPS_CUSTOM_CAPTIONS` | 2 por corte | 🔵 Comentário: "recurso ainda não disponível na interface" (ver conflito em §15) |
| Legendas | `PRICE_SUBTITLES_PER_MINUTE` | 1 | Usado só no orçamento da AI Video Factory (planejada) |
| Legendas | `PRICE_SUBTITLE_TRANSLATION_PER_MINUTE` | 1 | 🔵 "recurso ainda não disponível" |
| YouTube | `PRICE_YT_SCRIPT` | 10 | Roteiro |
| YouTube | `PRICE_YT_SCRIPT_TOOL` | 2 | Expandir, resumir, mudar tom |
| YouTube | `PRICE_YT_IDEA_ANALYSIS` | 5 | Análise de vídeo de referência |
| YouTube | `PRICE_YT_STYLE_ANALYSIS` | 8 | Estilo personalizado |
| YouTube | `PRICE_YT_VOICE_PER_MINUTE` | 2 | Narração |
| YouTube | `PRICE_YT_IMAGE_SCENE` | 4 | Imagem por cena |
| YouTube | `PRICE_YT_RENDER_PER_MINUTE` | 5 | Montagem |
| YouTube | `PRICE_YT_THUMBNAIL` | 4 | — |
| YouTube | `PRICE_YT_METADATA` | 3 | Títulos, descrição, tags |
| YouTube | `PRICE_YT_VIDEO_SCENE` | 30 | ⚫ **Sem uso** desde `b8af120`; substituído por imagem (4) + 6/s. Não editável no admin, mas ainda no `.env.example` |
| Contas | `WELCOME_CREDITS` | 30 | Após confirmar o e-mail |
| Planos | `UPGRADE_MIN_CHARGE_CENTS` | R$ 5,00 | Mínimo do upgrade (comentário: "confirmar no Sandbox") |
| Planos | `SUBSCRIPTION_GRACE_DAYS` | 3 dias | Tolerância de atraso |
| Planos | `ADDON_REQUIRES_SUBSCRIPTION` | 1 (sim) | — |
| Planos | `PLAN_ACCESS_ENFORCED` | 0 (desligado) | Ver §5.2 |
| Finanças | `TARGET_MARGIN_PERCENT` | 60% | Meta, não margem medida |

Exemplos de animação: cena de 4,2 s → 5 s × 6 = 30 créditos; cena de 15 s → limitada a 10 s → 60 créditos (o último quadro fica parado no restante). Cena "vídeo" do YouTube de 8 s: 4 + 48 = **52 créditos**.

### 6.7 Controle de saldo e concorrência
- Atualização atômica e condicional do saldo; lotes lidos com bloqueio de linha (`SELECT ... FOR UPDATE`) no PostgreSQL.
- Um projeto só pode ter um job pago em andamento (`assert_project_idle`, erro 409 `project_busy`).
- Testes de reservas simultâneas (`test_credits.py`) e de concorrência em PostgreSQL (`test_postgres_concurrency.py`).

### 6.8 Prevenção de cobranças duplicadas
- Toda ação paga aceita `Idempotency-Key`; o par (usuário, chave) é único no banco — repetir o clique devolve o mesmo job.
- O worker só executa um job se conseguir mudar o estado de "na fila" para "rodando": reentregas da fila nunca executam nem cobram duas vezes.
- Créditos de pagamento usam chaves únicas (`payment:{id}:credit`, `:cycle:k`...); webhooks são deduplicados por (provedor, id do evento).

### 6.9 Erros e interrupções
- Sinal de vida do job a cada 60 s; sem sinal por 10 min → falha técnica com reembolso.
- Tarefa a cada 15 min reenfileira jobs parados e encerra, com reembolso, os que passaram de 24 h na fila ou 6 h rodando.
- O custo já pago aos fornecedores é preservado no registro do job mesmo quando o usuário é reembolsado, para o relatório de margem enxergar a perda.

### 6.10 Histórico
Extrato em `/app/creditos` (`GET /credits/transactions`, com filtros) e histórico de jobs e pagamentos em `/app/historico`. Ajustes manuais do admin exigem motivo e geram auditoria.

### 6.11 Custo interno × créditos cobrados
- **Créditos cobrados** = preço da tabela (ou cálculo do modo variável).
- **Custo interno** = quanto o CLIPIA paga aos fornecedores, registrado em centavos de real em `generation_jobs.provider_cost_cents` (`jobs.add_cost`): tarifas em dólar × `USD_BRL_RATE` + tokens do LLM pela tabela `MODEL_COSTS` do admin.
- **Atenção:** `USD_BRL_RATE` vem **0** e `MODEL_COSTS` vem **vazio**; hoje o custo registrado fica zero até a configuração. Em produção o câmbio é obrigatório quando há fornecedor cobrado em dólar.
- Tarifas de referência no código (comentários citam 12/2026; **não conferidas com faturas reais**): Deepgram US$ 0,0043/min; Polly Neural US$ 16 por milhão de caracteres; Gemini ~US$ 0,034 por imagem 1K; Runway 5 créditos Runway/s × US$ 0,01 = US$ 0,05 por segundo.
- Ilustração com câmbio hipotético de R$ 5,50: 1 s de animação custa ~R$ 0,28 ao CLIPIA e é cobrado 6 créditos, o que equivale a ~R$ 0,80–1,49 conforme o plano/pacote de origem do crédito. **Ilustração, não margem confirmada.**

---

## 7. Inteligência artificial e provedores

### 7.1 Como os provedores são escolhidos
`backend/app/providers/registry.py` + `config.py:Settings.provider()`:
- `AI_PROVIDER_MODE=mock` (**padrão**) → tudo simulado; `live` → LLM real (Anthropic) e demais "aguardando configuração" até que cada `*_PROVIDER` seja definido.
- O admin pode desligar qualquer provedor (bloqueio antes de cobrar).
- Em produção **jobs simulados são proibidos** (nunca se cobra por conteúdo de demonstração) e a API não sobe se um provedor real estiver selecionado sem chave.

### 7.2 Provedores

| Provedor | Finalidade | Modelo confirmado no código | Variáveis (só nomes) | Estado |
|---|---|---|---|---|
| **Anthropic (Claude)** | Roteiros (3D e YouTube), escolha de momentos dos cortes, ferramentas de roteiro, metadados, análise de referências e de estilo (visão) | `ANTHROPIC_MODEL` padrão `claude-opus-5-5`, esforço `medium`, saída em JSON estruturado | `LLM_PROVIDER`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `ANTHROPIC_EFFORT` | 🟡 `providers/llm.py`; nunca executado com chave real |
| **Deepgram** | Transcrição com tempo por palavra (legenda karaokê) | `nova-3`, pt-BR | `TRANSCRIPTION_PROVIDER`, `DEEPGRAM_API_KEY`, `DEEPGRAM_TIMEOUT_SECONDS`, `DEEPGRAM_USD_PER_MINUTE` | 🟡 `providers/deepgram.py` |
| **Amazon Polly (Neural)** | Narração (3D, YouTube, prévia de voz) | Motor `neural`, MP3 24 kHz; vozes pt-BR (Camila, Vitória, Thiago), pt-PT, en-US, es | `TTS_PROVIDER`, `POLLY_ACCESS_KEY_ID`, `POLLY_SECRET_ACCESS_KEY`, `POLLY_REGION`, `POLLY_USD_PER_MILLION_CHARS` | 🟡 `providers/polly.py` |
| **Google Gemini ("Nano Banana")** | Imagens das cenas e thumbnails, com até 4 referências de personagem | `gemini-nano-banana-2.1`, tamanho 1K | `IMAGE_PROVIDER`, `GEMINI_API_KEY`, `GEMINI_IMAGE_MODEL`, `GEMINI_IMAGE_SIZE`, `GEMINI_API_REVISION`, `GEMINI_IMAGE_TIMEOUT_SECONDS`, `GEMINI_USD_PER_MILLION_*` | 🟡 `providers/gemini_image.py` |
| **Runway** | Animação de imagem em vídeo (cenas marcadas no 3D; cenas "vídeo" no YouTube) | `gen4_turbo` (único aceito), 2–10 s, 16:9 / 9:16 / 1:1 | `ANIMATION_PROVIDER`, `RUNWAY_API_KEY`, `RUNWAY_API_VERSION`, `RUNWAY_VIDEO_MODEL`, `RUNWAY_CREDITS_PER_SECOND`, `RUNWAY_USD_PER_CREDIT`, `RUNWAY_TASK_TIMEOUT_SECONDS`, `ANIMATION_POLICY_REFUSALS_PER_DAY` | 🟡 `providers/runway.py` (commit mais recente) |
| **yt-dlp** (+ Twitch Helix opcional) | Importar vídeo público do YouTube/Twitch | — | `MEDIA_IMPORT_PROVIDER`, `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET` | 🟡 desligado por padrão; risco jurídico |
| **Google OAuth + YouTube Data/Analytics** | Conectar canais, ideias, publicação, analytics | Escopos readonly, upload, analytics e monetário (incrementais) | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`, `TOKEN_ENCRYPTION_KEY`, `YOUTUBE_API_KEY`, `YOUTUBE_*` (cotas) | 🔴 exige projeto Google e, para publicar como público, auditoria do Google |
| **Cloudflare R2** (ou disco local) | Armazenamento de arquivos | API S3 com URLs assinadas | `STORAGE_PROVIDER`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`, `SIGNED_URL_TTL_SECONDS` | 🟡 |
| **SMTP** | E-mails transacionais | — | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | 🟡 |
| **FFmpeg** | Montagem de vídeo, extração de áudio, cortes | — | `FFMPEG_BIN`, `FFPROBE_BIN`, `FFMPEG_DISABLED` | 🟡 incluído na imagem Docker; **nunca executado nos testes** |

Não há OpenAI, ElevenLabs ou outro provedor de IA no backend (verificado por busca no código).

### 7.3 Simulações (mock)
Usadas em desenvolvimento e testes (`providers/media_ai.py`, `llm.py:MockLLM`): imagem com gradiente e texto "MOCK", narração silenciosa, transcrição "[MOCK] trecho N", animação sem vídeo (zoom simples), importação com vídeo de teste. Renders simulados recebem marca d'água "MOCK"/"DEMONSTRAÇÃO". **Nenhum mock deve ser entendido como integração real.**

### 7.4 Limitações e dependências externas
- **Nenhum provedor validado com chave real**; custos reais não conferidos.
- Runway: recusas por segurança são cobradas pelo fornecedor; a API não tem chave de idempotência (o CLIPIA nunca reenvia uma criação incerta); limites de concorrência dependem do plano contratado na Runway (não estão no código).
- Gemini: até 4 referências; 2K aumentaria custo.
- Deepgram: 10 min de processamento por requisição, 2 GB por arquivo.
- Polly: só pt, en e es; usa `us-east-1` (sem voz Neural em `sa-east-1`).
- LLM: o custo só aparece no relatório se o modelo for cadastrado em `MODEL_COSTS`.

---

## 8. Integração de pagamentos

### 8.1 Provedores
`PAYMENT_PROVIDER` aceita `mock`, `mercadopago` ou `asaas` (padrão no código: `mock`; `.env.example`: `asaas`).

| Provedor | Estado |
|---|---|
| **Asaas** | 🟡 Provedor principal; implementação completa em `providers/asaas.py`, `services/payments.py`, `services/subscriptions.py`; testes extensos com API simulada; **homologação em Sandbox real não confirmada** |
| **Mercado Pago** | ⚫ Substituído pelo Asaas, código mantido (`providers/payment.py:MercadoPagoProvider`); pagamentos antigos ficam somente leitura; sem boleto nem upgrade. Remover ou manter: decisão pendente |
| **Mock** | ⚪ Desenvolvimento; QR Code falso "SEM VALOR REAL" e selo "Pagamento de teste"; proibido em produção |

### 8.2 Meios de pagamento (Asaas)
- **Pix:** QR Code e copia-e-cola exibidos no CLIPIA.
- **Boleto e cartão:** o usuário é levado à página do Asaas; **dados de cartão nunca passam pelo CLIPIA**.
- **Assinatura:** recorrência mensal ou anual criada no Asaas; cliente com CPF/CNPJ validado.

### 8.3 Webhooks e confirmação
- O Asaas envia eventos para `POST /api/v1/payments/webhook/asaas` com token próprio (`ASAAS_WEBHOOK_TOKEN`, 32–255 caracteres, **diferente da chave da API**), comparado em tempo constante.
- Cada evento é registrado uma única vez (`webhook_events`).
- **O conteúdo do webhook não é tratado como verdade**: o status é sempre reconsultado na API do Asaas antes de liberar créditos.
- Valor divergente → nada é liberado; evento `amount_mismatch` auditado.
- Falha temporária → resposta 503 para o Asaas reenviar.
- **Créditos só após confirmação válida** — voltar à página de sucesso não libera nada.

### 8.4 Pendentes, reconciliação e estornos
- Reconciliação automática a cada 30 min (fila `billing`), com espera crescente de 30 min a 24 h; após 8 tentativas → fila de revisão manual no admin.
- Recuperação de respostas perdidas (cobrança criada no Asaas sem resposta recebida), eventos fora de ordem e assinaturas órfãs.
- Estorno/chargeback: retira só os créditos daquele pagamento; se o saldo não cobrir, o déficit é registrado; estorno negado ou disputa revertida devolve os créditos.
- Duplicidade comprovada → estorno automático (`ASAAS_AUTO_REFUND = true`); boleto ou falha vão para a fila manual.
- Monitor do worker de cobrança no admin e em `/health/ready`.

### 8.5 Sandbox × produção
- Sandbox exige a URL `api-sandbox.asaas.com/v3`; chave de produção com ambiente sandbox (ou o contrário) impede o sistema de subir.
- Produção exige `ASAAS_ALLOW_PRODUCTION=true` (padrão false), `PAYMENT_PROVIDER` diferente de mock e ambiente não-sandbox.
- Rotas de simulação (`mock-approve`, `mock-charge`) respondem 404 em produção.

### 8.6 O que foi testado

| Item | Evidência |
|---|---|
| Fluxos Asaas (criação, webhook, recuperação, fora de ordem, idempotência, estornos, reconciliação, monitor) | ~100 testes automatizados com API simulada (`test_asaas*.py`, `test_billing_monitor.py`) |
| Concorrência financeira em PostgreSQL | `test_postgres_concurrency.py`, executado localmente (ver §12) |
| Pagamento real em Sandbox do Asaas | **Não confirmado** |
| Pagamento real em produção | **Não realizado** (proibido até autorização) |

O comentário em `config.py:125` ("Asaas — ambiente preparado; ainda sem serviço de cobrança ativo") descreve o estado da conta, não do código: a integração existe, mas não há conta de cobrança ativa confirmada.

---

## 9. Arquitetura e tecnologias

### 9.1 Tecnologias

| Camada | Tecnologia (versão no repositório) |
|---|---|
| Backend | Python 3.12, FastAPI 0.115.6, Uvicorn 0.34, Pydantic 2.10 |
| Banco | PostgreSQL 16 (produção), SQLAlchemy 2.0.36, Alembic 1.14 (18 migrations); SQLite apenas em testes |
| Filas | Celery 5.4 + Redis 7 (filas `default`, `maintenance`, `billing` + agendador `beat`) |
| Vídeo | FFmpeg/ffprobe (instalado na imagem Docker) |
| Arquivos | Disco local compartilhado ou Cloudflare R2 (boto3) |
| IA | SDK Anthropic; httpx para Deepgram, Gemini e Runway; boto3 para Polly; yt-dlp |
| Segurança | bcrypt, PyJWT, cryptography (Fernet) |
| Frontend | Next.js 16, React 19, TypeScript 6, TanStack React Query, react-hook-form + zod, Radix UI, Tailwind CSS 4 |
| Testes | pytest 8; Vitest 5 + Testing Library |
| Infra | Docker Compose: `db`, `redis`, `migrate`, `api`, `worker`, `worker-maintenance`, `worker-billing`, `beat`, `frontend` |

### 9.2 Diagrama de componentes

```mermaid
flowchart LR
    U[Usuário no navegador] -->|HTTPS| FE[Frontend Next.js]
    U -->|HTTPS com cookie| API[API FastAPI]
    U <-->|WebSocket chat e notificações| API
    API --> DB[(PostgreSQL)]
    API --> R[(Redis)]
    API --> ST[(Arquivos: disco ou Cloudflare R2)]
    BEAT[Celery beat - agendador] --> R
    R --> W1[Worker default - IA e render FFmpeg]
    R --> W2[Worker maintenance - limpeza, YouTube, lotes]
    R --> W3[Worker billing - reconciliação]
    W1 --> DB
    W1 --> ST
    W2 --> DB
    W3 --> DB
    W1 --> AI[Anthropic, Deepgram, Polly, Gemini, Runway]
    W1 --> YTDLP[yt-dlp YouTube e Twitch]
    W2 --> YT[Google OAuth e APIs do YouTube]
    API --> ASAAS[Asaas]
    ASAAS -->|webhook| API
    W3 --> ASAAS
    API --> SMTP[Servidor de e-mail SMTP]
```

### 9.3 Como as peças conversam
- O frontend chama a API diretamente (`NEXT_PUBLIC_API_URL`) com cookie de sessão; não há rotas de API no Next.js. A proteção de páginas no frontend é apenas visual — **a segurança real está no backend**.
- Trabalho pesado (IA, render) vai para a fila e roda nos workers; o frontend acompanha por consulta periódica (polling).
- Chat e notificações em tempo real por um WebSocket (`/api/v1/chat/ws`), distribuído entre servidores via Redis pub/sub.

### 9.4 Estrutura de pastas

```
PROJETO 1/
├── backend/
│   ├── app/
│   │   ├── main.py            # aplicação, middlewares, erros, health checks
│   │   ├── core/              # config, banco, sessão, segurança, rate limit, erros
│   │   ├── api/               # 11 grupos de rotas
│   │   ├── services/          # regras de negócio (~31 módulos)
│   │   ├── providers/         # integrações externas (IA, pagamentos, armazenamento)
│   │   ├── media/ffmpeg.py    # montagem de vídeos
│   │   ├── workers/           # Celery: filas, tarefas, agendamentos
│   │   ├── models.py          # tabelas
│   │   └── schemas.py         # formatos de entrada e saída
│   ├── alembic/versions/      # 18 migrations (0001 → 0018)
│   └── tests/                 # 43 arquivos de teste
├── frontend/
│   ├── app/                   # páginas: públicas, (auth), app, admin
│   ├── components/            # componentes por área
│   ├── hooks/, lib/           # acesso à API, tipos, utilidades
│   └── __tests__/             # testes Vitest
├── docs/                      # central de documentação (ver docs/README.md)
└── docker-compose.yml
```

Rotas (todas sob `/api/v1`): `auth`, `user_routes` (créditos, assinaturas, pagamentos, webhooks, projetos, arquivos, personagens, notificações), `studio_routes` (Clips e 3D), `/admin`, `/community`, `/chat`, `/youtube`, `/youtube/productions`, `/youtube/publications`, `/youtube/analytics`, `/youtube/batches`.

---

## 10. Banco de dados

PostgreSQL 16 em produção (SQLite só nos testes rápidos). 18 migrations lineares criadas entre 04 e 16/12/2026. Nenhum dado real de usuário consta do repositório.

| Grupo | Tabelas | Finalidade |
|---|---|---|
| Usuários | `users`, `user_profiles`, `user_blocks`, `notification_preferences` | Conta, papel (user/admin), bloqueio, versão do token, aceite de termos, reset de senha; perfil público; bloqueios entre usuários; preferências |
| Projetos e mídia | `video_projects`, `video_scenes`, `video_assets`, `video_edits` | Projeto (tipo, configurações, roteiro, exclusão lógica); cenas e cortes (narração, prompt, tempos, mídias, metadados como "animate"); arquivos (tipo, chave de armazenamento, se é simulado); edições cobradas |
| Personagens | `video_characters` | Nome, traços, voz, foto de referência |
| Jobs | `generation_jobs` | Cada processamento: tipo, estado, etapa, progresso, créditos, chave de idempotência, logs, erro, reembolso, custo interno, se é simulado |
| Créditos | `credit_wallets`, `credit_transactions`, `credit_reservations`, `credit_lots` | Ver §6.1 |
| Pagamentos | `payments`, `billing_customers`, `webhook_events`, `billing_runs` | Cobranças (método, valor, status, Pix/boleto, reconciliação, `is_test`); cliente no gateway; eventos recebidos (deduplicação); execuções da reconciliação |
| Assinaturas | `subscriptions`, `subscription_changes` | Uma por usuário: plano, ciclo, período, cancelamento, troca agendada; upgrades/downgrades idempotentes |
| Configuração e auditoria | `app_settings`, `provider_configs`, `admin_audit_logs` | Preços e planos editados no admin; provedores ligados/desligados; trilha de auditoria |
| Notificações | `notifications` | Avisos com deduplicação |
| Comunidade | `community_categories`, `community_posts`, `community_post_views`, `community_shares`, `community_likes`, `community_comments`, `community_comment_likes`, `community_follows`, `community_reports` | Rede social interna e denúncias |
| Chat | `chat_rooms`, `chat_room_members`, `chat_messages`, `chat_message_reactions`, `chat_message_attachments`, `chat_message_reads`, `chat_reports` | Bate-papo |
| YouTube | `youtube_channels`, `youtube_channel_credentials`, `youtube_ideas`, `youtube_templates`, `youtube_template_channels`, `youtube_styles`, `youtube_publications`, `youtube_upload_attempts`, `youtube_analytics_snapshots`, `youtube_video_metrics`, `youtube_batch_jobs`, `youtube_batch_items` | Canais (tokens criptografados), ideias, moldes, estilos, publicações, cotas, métricas, lotes |

Relacionamentos principais: usuário 1→N projetos → N cenas → N arquivos; usuário 1→1 carteira → N transações e lotes; job 1→1 reserva; usuário 1→1 assinatura → N pagamentos. **Planos e pacotes não são tabelas**: vêm da configuração, sobreponíveis por `app_settings`. Os segmentos de animação guardados para reaproveitamento usam `video_assets` (tipos `anim_cache`/`anim_cache_img`), sem migration nova.

Linha do tempo das migrations: 0001 base (plataforma, créditos, comunidade) · 0002 chat · 0003 preferências de notificação · 0004 assinaturas · 0005 configurações comerciais · 0006–0012 Estúdio YouTube (estúdio, moldes, estilos, produção, publicação, analytics, lote) · 0013 publicações na comunidade · 0014 créditos acumulativos e ciclo anual · 0015 Asaas · 0016 permissões por plano e upgrade proporcional · 0017 execuções de cobrança · 0018 reconciliação com backoff e upgrade idempotente.

---

## 11. Segurança e confiabilidade

### 11.1 O que existe (com evidência no código)

| Área | Implementação |
|---|---|
| Autenticação | bcrypt; JWT em cookie httpOnly/SameSite=lax/Secure em produção; revogação por versão do token; tempo constante no login |
| Autorização | Papéis user/admin; todas as rotas admin exigem admin; verificação de dono em projetos, personagens, canais, lotes e posts |
| Limite de requisições | Redis: 120/min geral, 10/min em autenticação; limites específicos de login, cadastro, geração, upload, webhook e checkout |
| CORS e cabeçalhos | Lista de origens permitidas; CSP, HSTS, X-Frame-Options, nosniff; WebSocket valida a origem |
| Uploads | Extensões permitidas, assinatura do arquivo, tamanho e duração máximos; imagens reprocessadas; proteção contra caminhos maliciosos |
| SSRF | Prévia de links bloqueia IPs internos; importação só aceita hosts do YouTube/Twitch |
| Credenciais | Somente em variáveis de ambiente do servidor; nunca no frontend; tokens do YouTube criptografados (Fernet); testes ignoram arquivos `.env` |
| Travas de produção | A API não sobe com chave fraca, SQLite, cookie inseguro, CORS aberto, sem SMTP, pagamento simulado, Asaas sandbox, provedor real sem chave, câmbio zerado (`config.production_errors`) |
| Webhooks | Token dedicado (Asaas) ou assinatura HMAC (Mercado Pago); deduplicação; reconsulta do status |
| Cobrança | Idempotência, reserva atômica, reembolso idempotente |
| Erros e logs | Mensagens genéricas ao usuário com ID da requisição; logs JSON opcionais; ações de admin auditadas |
| Concorrência | Bloqueio de linha por projeto; um job pago por projeto; captura condicional de jobs |
| Recuperação | Sinal de vida, reaper a cada 15 min, reembolso automático de jobs órfãos, descarte de resultado tardio |

### 11.2 Vulnerabilidades e pontos que precisam de auditoria
1. **Sem 2FA** e sem refresh token (sessão de 24 h).
2. **Uma única `SECRET_KEY`** assina sessão, e-mail, URLs locais e OAuth: rotacioná-la invalida tudo de uma vez.
3. **Sem token CSRF**; depende de SameSite=lax + CORS (reavaliar se frontend e API ficarem em subdomínios do mesmo domínio).
4. CSP do frontend permite `'unsafe-inline'` em scripts.
5. Se o Redis cair, o limite de requisições passa a ser por processo e o tempo real entre servidores para.
6. Senha padrão do Postgres no `docker-compose.yml` (precisa ser trocada) e Redis sem senha (apenas rede interna).
7. Conexões WebSocket abertas não são derrubadas após bloqueio/logout (validação só na conexão — não confirmado além do handshake).
8. Primeiro admin promovido por SQL manual.
9. Sem monitoramento externo (Sentry/Prometheus) e sem backup automatizado confirmado.
10. **Nunca houve auditoria de segurança externa (pentest).** Não é possível afirmar que o sistema é seguro — apenas que as proteções acima existem.

---

## 12. Testes e qualidade

### 12.1 O que existe
- **Backend:** 43 arquivos em `backend/tests` (~418 funções de teste; com as variações parametrizadas, cerca de 480 casos executados).
  - Financeiro: `test_asaas.py`, `test_asaas_recovery.py`, `test_asaas_out_of_order.py`, `test_asaas_idempotency_backoff.py`, `test_asaas_refunds.py`, `test_payments.py`, `test_subscriptions.py`, `test_plan_access.py`, `test_pricing_system.py`, `test_billing_monitor.py`, `test_credit_alerts.py`, `test_credits.py`.
  - Concorrência em PostgreSQL: `test_postgres_concurrency.py` (só roda com `TEST_DATABASE_URL`).
  - IA (respostas simuladas): `test_transcription_deepgram.py`, `test_tts_polly.py`, `test_image_gemini.py`, `test_animation_runway.py`.
  - Pipelines e jobs: `test_pipelines.py`, `test_jobs_state.py`, `test_media_import.py`, `test_infra_phase4.py`, `test_production.py`.
  - Segurança: `test_auth.py`, `test_auth_security.py`, `test_isolation.py`.
  - Produto: admin, chat, comunidade, notificações, dashboard, integração geral e 9 arquivos do Estúdio YouTube.
- **Frontend:** 1 arquivo (`frontend/__tests__/safe-next.test.ts`, 11 casos sobre redirecionamento seguro após login), checagem de tipos e lint. **Sem testes de tela ponta a ponta (E2E).**
- **Isolamento:** `backend/tests/conftest.py` força modo de teste, provedores e pagamento simulados, FFmpeg desligado, ignora `.env` e **bloqueia toda conexão de rede externa**.

### 12.2 Comandos

Backend (SQLite, padrão):

```powershell
cd backend; .venv/Scripts/python -m pytest -o addopts="" -q -p no:logging -W ignore::DeprecationWarning
```

PostgreSQL local (opcional): definir `TEST_DATABASE_URL=postgresql+psycopg://<usuario>@127.0.0.1:<porta>/<banco_de_teste>` antes do mesmo comando (só aceita host local).

Frontend:

```powershell
cd frontend; npx tsc --noEmit; npx eslint .; npx vitest run
```

### 12.3 Resultados verificáveis (código publicado em `b8af120`)

| Suíte | Resultado | Quando |
|---|---|---|
| Backend em SQLite | **476 passaram, 6 ignorados** (~8 min) | 18/12/2026, código idêntico ao publicado em `b8af120` |
| Backend em PostgreSQL 16 local | **481 passaram, 1 ignorado** | 18/12/2026, mesmo código |
| Frontend `tsc` | 0 erros | 18/12/2026 |
| Frontend `eslint` | 0 erros, 5 avisos pré-existentes | 18/12/2026 |
| Frontend `vitest` | 11/11 | 18/12/2026 |

Estes resultados **não foram reexecutados na data deste documento** (21/12/2026). Os testes ignorados no SQLite são principalmente os de concorrência que exigem PostgreSQL.

### 12.4 Mocks × serviços reais

| Tipo | Situação |
|---|---|
| Testes automatizados com respostas simuladas (IA, Asaas, Google) | ✅ Amplos |
| Banco PostgreSQL real local | ✅ Executado |
| Chamadas reais a Anthropic, Deepgram, Polly, Gemini, Runway | ❌ **Nunca executadas** |
| Asaas Sandbox real | ❌ Não confirmado |
| Render FFmpeg real | ❌ **Nunca executado** (FFmpeg ausente no ambiente de desenvolvimento) |
| Docker Compose, Redis e Celery reais | ❌ Não confirmado |
| Integração contínua (CI) | ❌ Não existe (`.github` ausente) |

---

## 13. Infraestrutura e publicação

### 13.1 Executar localmente

**Com Docker (recomendado):** copiar o exemplo de configuração e subir os serviços.

```powershell
Copy-Item backend/.env.example backend/.env
```

```powershell
docker compose up -d --build
```

Ordem automática: banco e Redis saudáveis → `migrate` (`alembic upgrade head`) → API, workers e beat → frontend (porta 3000; API na 8000).

**Sem Docker** (`docs/DEPLOY.md` §8): criar ambiente Python, `pip install -r requirements-dev.txt`, `alembic upgrade head`, `uvicorn app.main:app --reload`; workers com `celery -A app.workers.celery_app worker -Q default` (e `maintenance`, `billing`) e `celery -A app.workers.celery_app beat`. Em desenvolvimento, `CELERY_TASK_ALWAYS_EAGER=true` dispensa workers. Frontend: `npm install` e `npm run dev` em `frontend/`.

### 13.2 Configuração de provedores
Cada provedor real é ativado definindo `AI_PROVIDER_MODE=live`, o `*_PROVIDER` correspondente e sua chave (lista em §7.2). O admin pode desligar provedores e ajustar custos por unidade.

### 13.3 Variáveis obrigatórias em produção (apenas nomes)
`ENV=production`, `SECRET_KEY` forte (32+ caracteres), `DATABASE_URL` (PostgreSQL), `REDIS_URL`, `COOKIE_SECURE`, `CORS_ORIGINS` sem curinga, `API_PUBLIC_URL`/`FRONTEND_URL` em https, `CELERY_TASK_ALWAYS_EAGER=false`, `RATE_LIMIT_ENABLED=true`, armazenamento compartilhado (`STORAGE_LOCAL_SHARED`) ou R2 completo, `SMTP_HOST` e `SMTP_FROM`, `PAYMENT_PROVIDER=asaas` com `ASAAS_API_KEY`, `ASAAS_ENV=production`, `ASAAS_WEBHOOK_TOKEN`, `ASAAS_ALLOW_PRODUCTION=true`, chave de cada provedor de IA escolhido, `USD_BRL_RATE` > 0, `TOKEN_ENCRYPTION_KEY` se houver Google. Frontend: `NEXT_PUBLIC_API_URL` (embutida no build).

### 13.4 Hospedagem necessária
- Servidor(es) com Docker Compose (ou plataforma gerenciada, com R2 obrigatório), dois domínios HTTPS (site e API) e proxy reverso com suporte a WebSocket.
- PostgreSQL e Redis não expostos à internet; beat em instância única.
- Workers de render com CPU/memória adequadas (padrão 2 CPUs / 4 GB por worker).
- Backup diário do banco e do armazenamento (recomendado em `docs/DEPLOY.md`; não automatizado).
- **Escolha da hospedagem: não confirmada.**

### 13.5 O que falta para abrir ao público
Ver §14 e §16.1: contas e chaves reais dos fornecedores, homologação do Asaas, primeira execução real da infraestrutura e do FFmpeg, testes reais de custo, decisão sobre permissões dos planos, revisão jurídica, monitoramento e backup.

---

## 14. Estado atual do desenvolvimento

| Área | Estado | O que já foi feito | O que falta |
|---|---|---|---|
| Autenticação e contas | ✅ Pronto | Cadastro, login, e-mail, senha, revogação, limites | SMTP real; 2FA (opcional) |
| Créditos (motor) | ✅ Pronto | Reserva/captura/reembolso, lotes, idempotência, concorrência em PostgreSQL | Validar com tráfego real |
| Preços | 🟠 Provisório | Tabela completa editável no admin | Definição comercial final com custos reais |
| Planos e permissões | 🟠 Em desenvolvimento | Planos, anual, upgrade/downgrade, mecanismo de permissões | Decidir ferramentas por plano e ligar `PLAN_ACCESS_ENFORCED`; benefícios "em breve" |
| Pagamentos (Asaas) | 🟡 Precisa de validação real | Pix, boleto, cartão, webhook, reconciliação, estornos | Homologação no Sandbox real; conta de produção |
| AI Clips | 🟡 Precisa de validação real | Pipeline completo, karaokê, edição | Chaves Deepgram/Anthropic; FFmpeg real |
| AI Video 3D | 🟡 Precisa de validação real | Roteiro, personagens, imagens, voz, animação por cena | Chaves Gemini/Polly/Runway; teste real de custo; FFmpeg real |
| Estúdio YouTube | 🟡 / 🔴 Bloqueado em parte | Ideias, moldes, estilos, produção, lote, publicação, analytics | Projeto Google + OAuth + auditoria do app; chaves de IA |
| AI Video Factory | 🔵 Pendente | Apenas orçamento | Produto inteiro |
| Comunidade e chat | ✅ Pronto | Completo, com moderação | Teste com carga real |
| Admin | ✅ Pronto | Gestão completa e auditoria | Tela para promover admin |
| Infraestrutura | 🔴 / 🟡 | Docker Compose, filas, health checks, travas de produção | Primeira execução real, hospedagem, HTTPS, backup, monitoramento, CI |
| Testes | 🟠 | ~480 casos no backend; 11 no frontend | E2E, testes reais com fornecedores, CI |
| Documentação | ✅ | Central em `docs/` (índice `docs/README.md`): arquitetura, API e lista completa de endpoints, integrações, financeiro, onboarding, guia de nova integração, deploy e este documento | Manter atualizada a cada mudança |
| Jurídico | 🔵 | Termos e privacidade no site; aviso de direitos de imagem | Revisão jurídica (yt-dlp, uso de imagem, LGPD) — não confirmada |

---

## 15. Problemas conhecidos e limitações

| # | Descrição | Impacto | Gravidade | Situação | Próxima ação |
|---|---|---|---|---|---|
| 1 | Nenhuma integração de IA testada com chave real | Custos, formatos e erros reais desconhecidos | **Crítica** | Aberto | Contratar contas e fazer testes reais controlados |
| 2 | Asaas nunca homologado em Sandbox real | Risco de falha na cobrança | **Crítica** | Aberto | Homologação completa no Sandbox |
| 3 | Infraestrutura real (Docker, Redis, Celery, FFmpeg) nunca executada; render real nunca testado | Vídeos podem falhar em produção | **Crítica** | Aberto | Ambiente de homologação e renders reais |
| 4 | Benefícios de plano não protegidos (`PLAN_ACCESS_ENFORCED=0`, planos "legacy") | Planos só diferem por créditos; exclusividades anunciadas (Personagens e Lote no Pro) não aplicadas | Alta | Aberto | Decisão comercial + configuração |
| 5 | Muitos benefícios anunciados como "em breve" | Expectativa do cliente | Alta | Aberto | Retirar da venda ou implementar |
| 6 | `USD_BRL_RATE=0` e `MODEL_COSTS` vazio por padrão | Custo e margem aparecem zerados | Alta | Aberto (câmbio obrigatório em produção) | Configurar no deploy e no admin |
| 7 | Preços oficialmente provisórios | Margem desconhecida | Alta | Aberto | Revisar com custos reais |
| 8 | Sem monitoramento externo e sem backup automatizado | Incidentes não detectados; perda de dados | Alta | Aberto | Alertas e backup diário |
| 9 | Sem CI, sem testes E2E, 1 arquivo de teste de frontend | Regressões podem passar | Média | Aberto | Pipeline de CI |
| 10 | Importação por link (yt-dlp) com risco jurídico e de bloqueio | Funcionalidade instável/contestável | Média | Desligada por padrão | Parecer jurídico |
| 11 | Conflito: `PRICE_CLIPS_CUSTOM_CAPTIONS` "não disponível na interface", mas `services/clips.py` trata a legenda karaokê como personalizada | Possível cobrança de item descrito como indisponível | Média | **Não confirmado** se a interface envia a opção | Verificar e decidir |
| 12 | Runway: recusas cobradas pelo fornecedor; sem idempotência; concorrência limitada pelo plano Runway | Custo e filas | Média | Mitigado (bloqueio após 3 recusas/24 h) | Contratar plano adequado |
| 13 | Pontos de segurança da §11.2 (sem 2FA, sem token CSRF, `unsafe-inline`, senha padrão do Postgres) | Superfície de ataque | Média | Aberto | Auditoria de segurança |
| 14 | `docs/DEPLOY.md` e `docs/API.md` descreviam só o Mercado Pago | Confusão na implantação | Baixa | **Resolvido** na atualização da documentação | — |
| 15 | Comentário em `config.py` diz "Asaas … ainda sem serviço de cobrança ativo" | Ambiguidade | Baixa | Aberto | Ajustar após ativar conta |
| 16 | `PRICE_YT_VIDEO_SCENE` sem uso ainda no `.env.example`; `PRICE_ANIMATION_PER_SECOND` ausente dele; ajuste antigo do admin a esse preço é ignorado | Configuração confusa | Baixa | Aberto | Limpar configuração |
| 17 | Limite de recusas de animação conta também recusas de imagem (mesmo código `content_policy`) | Bloqueio indevido da animação | Baixa | Aberto | Separar códigos |
| 18 | Limpeza periódica de animações guardadas processa até 200 projetos por ciclo, sem ordem | Limpeza lenta em escala | Baixa | Aberto | Ordenar/paginar |
| 19 | Transições "glitch/whip pan/deslize" do Estúdio viram fade simples | Efeito diferente do nome | Baixa | Aberto | Implementar ou renomear |
| 20 | Documentos internos de planejamento (não versionados) desatualizados em itens já resolvidos | Leitura equivocada do estado | Baixa | Aberto | Usar este documento como referência |

---

## 16. Roadmap e próximas etapas

### 16.1 Crítico para lançamento
1. **Contas e chaves reais dos fornecedores** (Anthropic, Deepgram, AWS Polly, Google Gemini, Runway com plano adequado) — sem elas o produto não gera conteúdo real.
2. **Testes reais controlados de custo e qualidade** com cada fornecedor — confirmar formatos, erros e custo por vídeo para fechar os preços.
3. **Homologação do Asaas em Sandbox** (Pix, boleto, cartão, assinatura, upgrade, estorno, webhooks) e depois conta de produção — sem isso não há receita.
4. **Ambiente de homologação com a infraestrutura real** (Docker, PostgreSQL, Redis, Celery, FFmpeg) e renderização real dos três produtos.
5. **Hospedagem, domínios, HTTPS, R2 e SMTP** com as variáveis de produção.
6. **Backup automático e monitoramento/alertas.**
7. **Decisão e configuração dos planos** (o que cada plano libera; ligar o controle) e retirada ou entrega dos benefícios "em breve" — evita vender o que não existe.

### 16.2 Importante para lançamento
- Projeto Google com OAuth e auditoria do app do YouTube (sem ela, uploads ficam privados).
- Revisão jurídica: termos, privacidade/LGPD, direitos de imagem, importação por link.
- CI com testes automáticos e testes E2E básicos do frontend.
- Revisão de segurança (CSRF, CSP, senhas padrão, rotação de chaves).

### 16.3 Melhorias pós-lançamento
- Limites do plano gratuito e marca d'água; simultaneidade e armazenamento por plano.
- Transições reais no Estúdio YouTube; legenda karaokê no 3D e no YouTube.
- Separar recusas de imagem e de animação; aprimorar a limpeza periódica.
- Tela para promover administradores; 2FA.

### 16.4 Evoluções futuras (planejadas, não implementadas)
- **AI Video Factory** (só o orçamento existe).
- Espaço para equipes, gestão de clientes e relatórios (plano Agency).
- Tradução de legendas.
- Possível reestruturação dos planos por produto (Clips / 3D / YouTube / All Access) — proposta de documento interno, **não aprovada nem implementada**.

---

## 17. Decisões importantes do projeto

| Tema | Decisão | Situação | Evidência |
|---|---|---|---|
| Pagamentos | Asaas como gateway principal; Mercado Pago mantido como legado | Aprovada | `925af4c`, `config.py` |
| Pagamentos | Créditos só após confirmação válida; webhook com token próprio; reconsulta do status | Aprovada | `services/payments.py` |
| Pagamentos | Apenas Sandbox até autorização; produção exige `ASAAS_ALLOW_PRODUCTION` | Aprovada | `config.asaas_errors` |
| Pagamentos | Estorno automático só para duplicidade comprovada | Aprovada | `d5acec4`, `ASAAS_AUTO_REFUND` |
| Pagamentos | Manter ou remover o Mercado Pago | **Pendente** | — |
| Créditos | Falha técnica = reembolso integral; erro do usuário = cobrado | Aprovada | `services/jobs.py` |
| Créditos | Boas-vindas só após confirmar e-mail, uma vez por e-mail | Aprovada | `9e57a56` |
| Créditos | Créditos de assinatura acumulam; anual libera 1/12 por mês | Aprovada | `config.py`, migration 0014 |
| Preços | Telas usam os preços do backend; promessas de "edições gratuitas" removidas | Aprovada | `c98b603`, `4ca154c` |
| Preços | Animação por IA = 6 créditos/s, editável; cena "vídeo" do YouTube = imagem + 6/s (substitui 30 fixos) | Aprovada | `b8af120` |
| Preços | Valores finais de planos, créditos e pacotes | **Provisórios** | Comentário em `config.py` |
| Planos | Upgrade proporcional imediato; downgrade na próxima cobrança; tolerância de 3 dias | Aprovada | `a070e3a` |
| Planos | Ferramentas por plano e ativação do controle | **Pendente** | `PLAN_ACCESS_ENFORCED=0` |
| Provedores | Claude (LLM), Deepgram Nova-3, Polly Neural, Nano Banana 2.1, Runway Gen-4 Turbo | Aprovadas e implementadas (não validadas) | `cb09b9c`, `18e6c18`, `1e5bafb`, `b8af120` |
| Provedores | Animações pagas guardadas e reaproveitadas após falha; usuário paga só no sucesso | Aprovada | `b8af120` |
| Produto | Animação opcional por cena no 3D (o usuário escolhe as cenas) | Aprovada | `b8af120` |
| Produto | Nada é publicado no YouTube sem confirmação explícita | Aprovada | `services/youtube_publish.py` |
| Produto | Aviso de direitos de imagem em personagens | Aprovada | `5ba4b35` |
| Arquitetura | Filas separadas (default, maintenance, billing) e monitor do worker de cobrança | Aprovada | `01e403e`, `10a84ba` |
| Segurança | Token só em cookie httpOnly; logout revoga a sessão; SMTP obrigatório em produção | Aprovada | `916eded` |
| Infra | Escolha da hospedagem | **Pendente** | — |
| Produto | AI Video Factory | **Planejada** | Menu "Em breve" |

---

## 18. Glossário

| Termo | Explicação simples |
|---|---|
| **SaaS** | "Software como serviço": programa usado pelo navegador e pago por assinatura |
| **API** | Porta de comunicação entre sistemas; o site conversa com o servidor por ela, e o CLIPIA conversa com os fornecedores de IA pelas APIs deles |
| **Backend / Frontend** | Backend é o "motor" no servidor (regras, banco, cobranças); frontend é a parte visual no navegador |
| **Webhook** | Aviso automático de um sistema para outro (ex.: o Asaas avisa "pagamento confirmado") |
| **Worker** | Programa no servidor que executa as tarefas pesadas da fila (gerar vídeos) |
| **Job** | Uma tarefa de processamento ("gerar a história X"), com estado, progresso e custo |
| **Fila (Celery/Redis)** | Lista de tarefas esperando um worker livre |
| **Mock** | Simulação usada em testes e demonstração, sem o serviço real |
| **Créditos** | Moeda interna; cada ação consome uma quantidade definida |
| **Reserva / captura** | Separar créditos no início do job e cobrá-los de fato no fim |
| **Idempotência** | Garantia de que repetir a mesma ação (clique duplo, aviso repetido) não gera efeito duplicado |
| **Pipeline** | Sequência de etapas automáticas (transcrever → escolher momentos → cortar → legendar) |
| **Renderização** | Montagem do arquivo final de vídeo a partir de imagens, áudio e legendas |
| **FFmpeg** | Programa padrão de mercado que monta e converte os vídeos |
| **Transcrição** | Converter a fala do vídeo em texto, com o tempo de cada palavra |
| **TTS** | "Texto para fala": voz sintética que lê a narração |
| **LLM** | Modelo de linguagem (IA de texto); aqui, o Claude da Anthropic |
| **Prompt** | Instrução em texto enviada à IA |
| **Migration** | Script que cria ou altera tabelas do banco de forma controlada |
| **Sandbox** | Ambiente de testes do gateway de pagamento, sem dinheiro real |
| **Chargeback** | Contestação de uma compra no cartão pelo cliente |
| **Reconciliação** | Conferência periódica entre o que o CLIPIA registrou e o que o gateway informa |
| **OAuth** | Autorização para o CLIPIA acessar o canal do YouTube do usuário sem conhecer a senha dele |
| **Rate limit** | Limite de requisições por minuto para evitar abuso |
| **CI** | Integração contínua: testes automáticos a cada mudança no código |
| **E2E** | Teste "ponta a ponta" que simula o usuário clicando nas telas |
| **Zoom suave (Ken Burns)** | Movimento de câmera simples sobre uma imagem parada |

---

## 19. Conclusão executiva para o sócio

**O que estamos construindo.** Uma plataforma brasileira, em português, que reúne três ferramentas de vídeo com IA — cortes automáticos, vídeos narrados com imagens e animação, e produção completa para YouTube — cobradas por assinatura com créditos.

**Estágio atual.** O software está **construído e extensamente testado em laboratório**: cerca de 480 testes automáticos do servidor passaram, inclusive em banco PostgreSQL, sobre a versão publicada. Mas ele **ainda não rodou no mundo real**: nenhuma IA foi chamada com conta real, nenhum pagamento (nem de teste no Asaas) foi confirmado, e a montagem real dos vídeos e os servidores de produção nunca foram executados. É um produto **pronto para homologação, não para lançamento**.

**O que já representa valor.**
- Três produtos integrados, com fluxo completo do pedido ao vídeo.
- Motor financeiro sólido: reserva de créditos, reembolso automático em falhas, proteção contra cobrança duplicada, reconciliação com o gateway, painel administrativo e auditoria.
- Integrações com fornecedores de IA de primeira linha já programadas.
- Comunidade, chat, notificações e publicação segura no YouTube.

**Principais riscos.**
1. Custo real dos fornecedores pode ser maior que o previsto (preços em créditos ainda provisórios).
2. Problemas de integração só aparecerão com contas reais.
3. Os planos hoje só diferem em preço e créditos; benefícios exclusivos anunciados não estão ativos.
4. Dependência de terceiros: aprovação do Google para vídeos públicos, limites da Runway, homologação do Asaas.
5. Riscos jurídicos: imagem de pessoas e importação de vídeos do YouTube.
6. Ainda sem monitoramento e backup automatizado.

**O que falta para lançar.** Contratar as contas dos fornecedores, medir custos reais, homologar o Asaas, montar o servidor de produção com backup e monitoramento, decidir os planos e revisar o jurídico (detalhes em §16.1).

**Decisões empresariais pendentes.**
- Orçamento para contas de IA (incluindo plano pago da Runway) e para os testes reais.
- Preço final de planos, créditos e pacotes depois de medir os custos.
- O que cada plano libera e o que fazer com os benefícios "em breve".
- Hospedagem e orçamento mensal de infraestrutura.
- Manter ou remover o Mercado Pago.
- Ativar ou não a importação por link do YouTube (risco jurídico).
- Prioridade da AI Video Factory e dos recursos para agências.

---

## 20. Referências e rastreabilidade

| Arquivo | Função | Trechos relevantes |
|---|---|---|
| `backend/app/core/config.py` | Configuração: preços, planos, pacotes, provedores, travas | `PLANS_JSON`, `PACKAGES_JSON`, `FREE_PLAN_JSON`, `PRICE_*`, `PLAN_ACCESS_ENFORCED` (l. 174), `USD_BRL_RATE` (l. 74), `ANTHROPIC_MODEL` (l. 76), `production_errors()`, `asaas_errors()` |
| `backend/.env.example` | Nomes das variáveis de ambiente | — |
| `backend/app/services/pricing.py` | Preços editáveis, tabela exibida, orçamento do Clips, planos | `EDITABLE`, `pricing_table`, `clips_breakdown`, `plans` |
| `backend/app/services/cost_engine.py` | Custo interno, modo variável, receita por crédito | `story_estimate`, `final_credits`, `revenue_per_credit_cents` |
| `backend/app/services/credits.py` | Carteira, reserva, captura, reembolso, lotes | `capture`, `refund`, expiração de lotes |
| `backend/app/services/jobs.py` | Ciclo de vida dos jobs, reembolso, recuperação | `create_job`, `run_job`, `fail_job`, `discard_outputs`, `add_cost`, `assert_project_idle`, `fail_if_orphaned` |
| `backend/app/services/entitlements.py` | Permissões por plano | `check_job`, `plan_tools` |
| `backend/app/services/payments.py`, `subscriptions.py` | Checkout, webhooks, reconciliação, assinaturas | `create_checkout`, `handle_asaas_webhook`, `apply_status`, `reconcile`, `change_plan`, `start_upgrade` |
| `backend/app/providers/asaas.py`, `payment.py` | Asaas, Mercado Pago e mock | Validação do token de webhook, `refund_payment` |
| `backend/app/providers/registry.py` | Escolha de provedores | `get_*`, `status`, `assert_enabled` |
| `backend/app/providers/llm.py`, `deepgram.py`, `polly.py`, `gemini_image.py`, `runway.py`, `media_ai.py`, `media_import.py`, `storage.py` | Integrações | `AnthropicLLM`, `DeepgramTranscription`, `PollyTTS`, `GeminiImage`, `RunwayAnimation`, mocks |
| `backend/app/services/clips.py` | AI Clips | `upload_source`, `start_process`, `handle_process`, `_render_one` |
| `backend/app/services/stories.py`, `animation.py` | Vídeo 3D e animação | `start_generate`, `animation_needed`, `_render`; `price`, `reuse`, `animate`, `assert_refusal_limit`, `purge` |
| `backend/app/services/youtube_production.py`, `youtube_*.py` | Estúdio YouTube | `_scene_price`, `_anim_seconds`, `produce_breakdown`; publicação, analytics, lote |
| `backend/app/media/ffmpeg.py` | Montagem dos vídeos | `render_story`, `render_youtube`, `cut_clip`, `write_ass_karaoke` |
| `backend/app/models.py` | Tabelas | Ver §10 |
| `backend/alembic/versions/0001…0018` | Histórico do banco | 0014 créditos acumulativos, 0015 Asaas, 0016 permissões, 0018 reconciliação |
| `backend/app/workers/celery_app.py`, `tasks.py` | Filas e agendamentos | Agenda do beat |
| `backend/app/api/*.py` | Rotas | `auth.py`, `user_routes.py`, `studio_routes.py`, `admin_routes.py`, `youtube_*_routes.py`, `chat_routes.py`, `community_routes.py` |
| `backend/app/main.py`, `core/security.py`, `core/deps.py`, `core/ratelimit.py` | Segurança da API | Middlewares, `admin_user`, JWT, limites |
| `backend/tests/` | Testes | `conftest.py` (isolamento de rede) e arquivos citados em §12 |
| `frontend/components/app-shell.tsx` | Menu e proteção visual | AI Video Factory "Em breve" |
| `frontend/components/stories/script-editor.tsx`, `story-view.tsx` | "Animar com IA" e bloqueio com roteiro não salvo | — |
| `frontend/components/credits/*`, `frontend/app/precos` | Carteira, checkout, planos | — |
| `frontend/app/admin/*` | Painel administrativo | `precos/page.tsx` |
| `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile` | Infraestrutura | Serviços e workers |
| `docs/README.md` (índice), `docs/ARQUITETURA.md`, `docs/API.md`, `docs/ENDPOINTS.md`, `docs/INTEGRACOES.md`, `docs/FINANCEIRO.md`, `docs/ONBOARDING.md`, `docs/GUIA_NOVA_INTEGRACAO.md`, `docs/DEPLOY.md` | Documentação técnica | Atualizados com o Asaas e o estado atual |
| Histórico Git | Decisões | Commits citados em §17 |

**Fontes não versionadas consultadas como histórico** (planejamento interno, parcialmente desatualizadas): `AUDITORIA_GERAL_CLIPIA.md`, `AUDITORIA_E1_E2_E3_ASAAS.md`, `PLANO_CORRECOES_ASAAS_RESTANTES.md`, `PLANO_MESTRE_FINALIZACAO_CLIPIA.md`. Onde divergem do código, prevaleceu o código e o conflito foi registrado.

---

*Documento elaborado a partir da análise do código do commit `b8af120`. Nenhuma credencial, chave ou dado pessoal foi incluído. Informações sem evidência estão marcadas como "Não confirmado no código ou na documentação disponível."*
