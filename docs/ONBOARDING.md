# Onboarding do desenvolvedor

Do zero até rodar o CLIPIA localmente, executar os testes e enviar a primeira contribuição. Comandos para **Windows (PowerShell)**, que é o ambiente usado no projeto; no Linux/macOS troque `.venv\Scripts\` por `.venv/bin/`.

## 1. Acesso ao GitHub

- Repositório **público**: `El3Pdrin/CLIPIA`, branch principal `master`. Qualquer pessoa pode ver o código; para alterar, é preciso aceitar o convite. Nunca envie chaves ou senhas.
- O dono do repositório convida você em *Settings → Collaborators*. Aceite o convite pelo e-mail ou em `https://github.com/El3Pdrin/CLIPIA/invitations`.
- Autenticação recomendada: [GitHub CLI](https://cli.github.com/) (`gh auth login`) ou chave SSH cadastrada na sua conta.

## 2. Programas necessários

| Programa | Versão | Para quê |
|---|---|---|
| Git | recente | Versionamento |
| Python | 3.12 | Backend (a imagem Docker usa `python:3.12-slim`) |
| Node.js | 22 | Frontend (a imagem Docker usa `node:22-alpine`) |
| PostgreSQL | 16 | Banco (ou use Docker) |
| Redis | 7 | Filas, rate limit e tempo real (opcional em dev com `CELERY_TASK_ALWAYS_EAGER=true`) |
| Docker Desktop | recente | Opcional: sobe tudo com `docker compose` |
| FFmpeg / ffprobe | recente | Necessário para renderizar vídeos de verdade; sem ele, no modo de demonstração o sistema grava "manifestos" em vez de vídeos |

## 3. Clonar e configurar o Git

```powershell
git clone https://github.com/El3Pdrin/CLIPIA.git
```

```powershell
cd CLIPIA; git config user.name "Seu Nome"; git config user.email "seu-email-do-github"
```

### 3.1 Caminho rápido — sem Docker, PostgreSQL ou Redis

Para ver as telas e mexer no código só com Python 3.12 e Node.js, usando SQLite. No primeiro terminal, a partir da raiz do projeto, rode um comando por vez:

```powershell
cd backend
```

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

```powershell
Set-Content .env -Encoding ascii -Value 'DATABASE_URL=sqlite:///./dev.db','CELERY_TASK_ALWAYS_EAGER=true','RATE_LIMIT_ENABLED=false','FFMPEG_DISABLED=true','STORAGE_LOCAL_DIR=./storage','WORK_DIR=./storage/work'
```

```powershell
.venv\Scripts\python -m alembic upgrade head
```

```powershell
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

O `Set-Content` substitui o `backend/.env`, se já existir. Deixe esse terminal aberto e, em outro, também a partir da raiz:

```powershell
cd frontend
```

```powershell
npm.cmd ci
```

```powershell
npm.cmd run dev
```

Abra `http://localhost:3000` e crie uma conta. Sem SMTP, o link de confirmação de e-mail aparece no terminal do backend.

Limites: a IA é simulada, a montagem de vídeo fica desligada e o YouTube só conecta com credenciais próprias ([DEPLOY.md](DEPLOY.md)). SQLite serve só para desenvolvimento; para trabalhar com banco, concorrência ou filas, use o caminho A ou B.

## 4. Caminho A — tudo com Docker

```powershell
Copy-Item backend/.env.example backend/.env
```

Edite `backend/.env` (nunca versionado): para desenvolvimento troque `ENV=production` por `ENV=development`, defina um `SECRET_KEY` qualquer longo e mantenha `AI_PROVIDER_MODE=mock` e `PAYMENT_PROVIDER=mock` até ter chaves de teste. Depois:

```powershell
docker compose up -d --build
```

A ordem é automática: Postgres e Redis → `migrate` (`alembic upgrade head`) → API (porta 8000), workers, beat → frontend (porta 3000). Abra `http://localhost:3000`.

## 5. Caminho B — serviços locais (desenvolvimento do dia a dia)

### 5.1 Banco PostgreSQL

Crie um usuário e um banco locais (ex.: `clipia`/`clipia`), por exemplo com o `psql` ou um container:

```powershell
docker run -d --name clipia-pg -e POSTGRES_USER=clipia -e POSTGRES_PASSWORD=clipia -e POSTGRES_DB=clipia -p 5432:5432 postgres:16-alpine
```

### 5.2 Backend

```powershell
cd backend; python -m venv .venv; .venv\Scripts\pip install -r requirements-dev.txt
```

```powershell
Copy-Item .env.example .env
```

No `backend/.env`, para desenvolvimento local:

| Variável | Valor sugerido |
|---|---|
| `ENV` | `development` |
| `SECRET_KEY` | qualquer texto longo (só local) |
| `DATABASE_URL` | `postgresql+psycopg://clipia:clipia@localhost:5432/clipia` |
| `REDIS_URL` | `redis://localhost:6379/0` (se tiver Redis) |
| `CELERY_TASK_ALWAYS_EAGER` | `true` (executa jobs na própria API, sem worker) |
| `AI_PROVIDER_MODE` | `mock` |
| `PAYMENT_PROVIDER` | `mock` |
| `STORAGE_PROVIDER` | `local` |
| `COOKIE_SECURE` | `false` (http local) |

O backend também lê `../.env.local` (raiz do projeto), que tem prioridade sobre `backend/.env`. Ambos são ignorados pelo Git.

Migrations e servidor:

```powershell
.venv\Scripts\alembic upgrade head
```

```powershell
.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

Documentação interativa da API: `http://localhost:8000/docs` (ativa fora de produção).

Workers (só se `CELERY_TASK_ALWAYS_EAGER=false`, com Redis rodando), cada um em um terminal:

```powershell
.venv\Scripts\celery -A app.workers.celery_app worker -Q default --pool solo --loglevel INFO
```

```powershell
.venv\Scripts\celery -A app.workers.celery_app worker -Q maintenance,billing --pool solo --loglevel INFO
```

```powershell
.venv\Scripts\celery -A app.workers.celery_app beat --loglevel INFO
```

(`--pool solo` é necessário para o Celery no Windows; em Linux use os comandos de [DEPLOY.md §8](DEPLOY.md#8-desenvolvimento-local-workers-migrations-e-testes).)

Nova migration (após alterar `models.py`): `.venv\Scripts\alembic revision --autogenerate -m "descricao"` — revise o arquivo gerado antes de commitar. **Nunca** apague migrations existentes.

### 5.3 Frontend

```powershell
cd frontend; Copy-Item .env.example .env.local; npm install
```

```powershell
npm run dev
```

`frontend/.env.local` contém `NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1` e `NEXT_PUBLIC_BRAND_NAME`. Variáveis `NEXT_PUBLIC_*` vão para o navegador — **nunca** coloque segredos nelas.

### 5.4 Primeiro acesso

1. Crie uma conta em `http://localhost:3000/cadastro`. Sem SMTP configurado, o link de confirmação de e-mail aparece no log da API.
2. Para virar admin localmente: `UPDATE users SET role='admin' WHERE email='seu-email';` no banco local.
3. Com `PAYMENT_PROVIDER=mock`, compras e assinaturas podem ser aprovadas pelo botão de simulação (marcado como teste).

## 6. Testes

Backend — SQLite temporário, provedores e pagamentos simulados, **rede externa bloqueada** (`backend/tests/conftest.py`); arquivos `.env` são ignorados:

```powershell
cd backend; .venv\Scripts\python -m pytest -o addopts="" -q -p no:logging -W ignore::DeprecationWarning
```

Um arquivo só: acrescente o caminho, ex. `tests/test_transcription_deepgram.py`.

Backend em PostgreSQL (inclui `test_postgres_concurrency.py`; só aceita host local e **apaga e recria** o banco indicado a cada teste — use um banco exclusivo de testes):

```powershell
$env:TEST_DATABASE_URL="postgresql+psycopg://clipia@127.0.0.1:5432/clipia_test"; .venv\Scripts\python -m pytest -o addopts="" -q -p no:logging -W ignore::DeprecationWarning
```

Frontend:

```powershell
cd frontend; npx tsc --noEmit; npx eslint .; npx vitest run
```

Últimos resultados registrados (código do commit `b8af120`, 18/12/2026): SQLite 476 passaram / 6 ignorados; PostgreSQL 481 passaram / 1 ignorado; `tsc` 0 erros; `eslint` 0 erros e 5 avisos antigos; `vitest` 11/11. Não há CI: **rode a suíte antes de abrir um PR**.

O que os testes **não** cobrem: chamadas reais aos fornecedores (IA, Asaas, Google), render real com FFmpeg e a infraestrutura Docker/Redis/Celery real. Detalhes por arquivo em [ARQUITETURA.md](ARQUITETURA.md) e [INTEGRACOES.md](INTEGRACOES.md).

## 7. Fluxo de trabalho com Git

1. Atualize o `master` local: `git switch master; git pull`.
2. Crie uma branch por tarefa: `git switch -c feat/integracao-<fornecedor>` (sugestão de prefixos: `feat/`, `fix/`, `docs/`).
3. Faça commits pequenos e descritivos (o histórico usa mensagens em português no imperativo, ex.: "Integra a transcrição real pelo Deepgram…").
4. Rode os testes (seção 6).
5. Envie: `git push -u origin feat/integracao-<fornecedor>`.
6. Abra o Pull Request para `master`: `gh pr create --base master` (ou pelo site). Descreva o que mudou, como testou e o que **não** foi validado (ex.: "sem chave real").
7. Revisão pelo outro sócio antes do merge.

**Evitar conflitos:**
- Combine antes quem mexe em arquivos centrais: `backend/app/core/config.py`, `backend/app/providers/registry.py`, `backend/app/services/jobs.py`, `backend/app/models.py`, `frontend/lib/types.ts`.
- Migrations: se duas branches criarem migration a partir da mesma `0018`, o Alembic terá duas "cabeças". Antes do merge, atualize sua branch (`git pull origin master`) e ajuste o `down_revision` da sua migration para a última existente.
- Atualize sua branch com o `master` com frequência e resolva conflitos localmente, rodando os testes de novo.
- Nunca use `git push --force` no `master` nem reescreva histórico compartilhado.

## 8. Regras do projeto

- Nunca versionar `.env`, chaves, tokens, senhas ou dados de usuários (o `.gitignore` bloqueia `.env*` e arquivos de credenciais, mas confira o `git status` antes de cada commit).
- Chaves de fornecedores ficam só no backend; o frontend nunca chama provedores.
- Não fazer chamadas pagas a fornecedores sem combinar antes.
- Não alterar preços, créditos ou regras de cobrança sem aprovação dos sócios.
- Pagamentos ficam no **Sandbox** do Asaas até liberação explícita.
- Mock não é integração: só considere uma integração pronta depois de validada com credencial real.

## 9. Desenvolvendo uma integração

Siga o [Guia de nova integração](GUIA_NOVA_INTEGRACAO.md). Ele mostra onde criar o provider, como registrar, configurar credenciais, tratar erros e retries, registrar custos, cobrar créditos, testar sem rede e preparar a produção.
