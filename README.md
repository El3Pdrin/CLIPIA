# CLIPIA

Plataforma SaaS brasileira de criação de vídeos com inteligência artificial. Reúne, com uma única carteira de créditos:

- **AI Clips** — transforma vídeos longos (upload ou link do YouTube/Twitch) em cortes curtos com legenda karaokê palavra a palavra.
- **AI Video 3D** — vídeos narrados a partir de uma ideia: roteiro por IA, imagens por cena com personagens próprios, narração e animação por IA opcional em cada cena.
- **Estúdio YouTube** — ideias com dados do YouTube, roteiro, cenas, narração, thumbnail, metadados, montagem, produção em lote, publicação agendada (sempre com confirmação explícita) e analytics.

Inclui também comunidade, bate-papo em tempo real, notificações, assinaturas e pacotes de créditos (Asaas: Pix, boleto e cartão) e painel administrativo completo.

## Tecnologias

| Camada | Stack |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, TanStack Query, Tailwind CSS 4 |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 |
| Dados e filas | PostgreSQL 16, Redis 7, Celery 5 |
| Mídia | FFmpeg, armazenamento local ou Cloudflare R2 |
| IA | Anthropic Claude, Deepgram, Amazon Polly, Google Gemini (Nano Banana), Runway |
| Pagamentos | Asaas (Mercado Pago mantido como legado) |

## Estado atual

**Em desenvolvimento — ainda não lançado.** O produto está implementado e coberto por cerca de 480 testes automatizados no backend (com serviços externos simulados), mas:

- nenhuma integração de IA foi validada com credenciais reais;
- o Asaas ainda não foi homologado no Sandbox real;
- a infraestrutura de produção e o render real com FFmpeg ainda não foram executados de ponta a ponta;
- preços em créditos são provisórios e as permissões por plano estão desligadas.

Detalhes no [documento mestre](docs/DOCUMENTACAO_COMPLETA_CLIPIA_PARA_SOCIO.md#14-estado-atual-do-desenvolvimento).

## Início rápido (Docker)

```powershell
Copy-Item backend/.env.example backend/.env
```

Edite `backend/.env` para desenvolvimento (`ENV=development`, um `SECRET_KEY` local, `AI_PROVIDER_MODE=mock`, `PAYMENT_PROVIDER=mock`) e suba:

```powershell
docker compose up -d --build
```

Frontend em `http://localhost:3000`, API em `http://localhost:8000/api/v1`. Sem Docker: [caminho rápido com SQLite](docs/ONBOARDING.md#31-caminho-rápido--sem-docker-postgresql-ou-redis). Testes e fluxo de Git: [guia de onboarding](docs/ONBOARDING.md).

## Documentação

| | |
|---|---|
| 📚 [Central de documentação](docs/README.md) | Índice de todos os documentos |
| 🧭 [Documento mestre](docs/DOCUMENTACAO_COMPLETA_CLIPIA_PARA_SOCIO.md) | Produto, negócio, estado e roadmap |
| 🛠️ [Onboarding e instalação](docs/ONBOARDING.md) | Ambiente local, testes, branches e Pull Requests |
| 🔌 [Guia de nova integração de API](docs/GUIA_NOVA_INTEGRACAO.md) | Como criar um provider seguindo os padrões do projeto |
| 🏗️ [Arquitetura](docs/ARQUITETURA.md) | Componentes, jobs, filas, banco e segurança |
| 📡 [API](docs/API.md) e [endpoints](docs/ENDPOINTS.md) | Contratos e lista completa de rotas |
| 🚀 [Deploy](docs/DEPLOY.md) | Produção e credenciais |

## Segurança

Repositório **público**: tudo o que for enviado fica visível para qualquer pessoa. Nunca versione arquivos `.env`, chaves, tokens, senhas ou dados de usuários; a documentação lista apenas os **nomes** das variáveis de ambiente.
