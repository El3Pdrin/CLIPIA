# Deploy em produção

Stack: PostgreSQL 16 · Redis 7 · API FastAPI (uvicorn) · worker Celery · Celery beat · frontend Next.js (standalone).
Tudo está descrito em `docker-compose.yml` (raiz) e nos Dockerfiles de `backend/` e `frontend/`.

## 1. Pré-requisitos
- Servidor com Docker e Docker Compose v2.
- Dois domínios com HTTPS. Exemplo: `seudominio.com.br` (frontend) e `api.seudominio.com.br` (API).
- Um proxy reverso com TLS (Caddy, Nginx ou Traefik) à frente dos serviços `frontend:3000` e `api:8000`.

## 2. Variáveis de ambiente
```bash
cp backend/.env.example backend/.env
```
Preencha `backend/.env`; todas as variáveis estão comentadas no arquivo. As obrigatórias em produção são:

| Variável | Valor |
|---|---|
| `ENV` | `production` |
| `SECRET_KEY` | aleatória, ≥ 32 caracteres: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `COOKIE_SECURE` | `true` |
| `API_PUBLIC_URL` / `FRONTEND_URL` | URLs `https://` públicas |
| `CORS_ORIGINS` | domínio(s) do frontend, separados por vírgula (sem `*`) |
| `TRUSTED_PROXY_HOPS` | nº de proxies à frente da API (normalmente `1`) |
| `LOG_JSON` | `true` (logs estruturados com `request_id`) |

Variáveis lidas pelo `docker-compose.yml`, de um `.env` na raiz ou do ambiente do shell:
- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`: troque a senha padrão.
- `NEXT_PUBLIC_API_URL`, por exemplo `https://api.seudominio.com.br/api/v1`. Entra no bundle durante o build do frontend.
- `NEXT_PUBLIC_BRAND_NAME`, `API_PORT`, `FRONTEND_PORT`.

Com `ENV=production`, a API **se recusa a subir** se alguma configuração for insegura. O motivo aparece no log de inicialização.

## 3. Subir
```bash
docker compose up -d --build
docker compose ps
docker compose logs -f api
```
A ordem de inicialização é:
1. `db` e `redis` ficam saudáveis.
2. `migrate` roda `alembic upgrade head` uma vez.
3. `api`, `worker` (gerações, fila `default`), `worker-maintenance` (rotinas e publicações agendadas no YouTube, fila `maintenance`), `worker-billing` (reconciliação de pagamentos, fila `billing`) e `beat` sobem.

Monitoramento da reconciliação financeira:
- `GET /api/v1/health/ready` responde `status: "degraded"` (HTTP 200) com códigos em `billing.problems` quando o Redis, a fila `billing`, o `worker-billing` ou o `beat` param, quando a reconciliação não tem rodada bem-sucedida há mais de 2 h ou quando a última rodada falhou/travou. Só o banco indisponível gera 503.
- Detalhes (execuções, duração, registros, erros, motivos) em Admin → Financeiro, seção "Monitoramento financeiro".
- `worker-billing` é saudável só quando responde a `celery inspect ping`; `beat`, quando o heartbeat no Redis tem menos de 2 min. O Docker reinicia containers que saem (`restart: unless-stopped`), mas não reinicia um container apenas "unhealthy": configure um alerta no `/health/ready` ou um reiniciador externo.
- `stop_grace_period: 12m` no `worker-billing`: o `docker compose stop` espera a rodada em andamento terminar.
- `worker` (renders): `stop_grace_period` de 30 min (`WORKER_STOP_GRACE`) e limites `WORKER_CPUS`/`WORKER_MEMORY`. Um render interrompido além desse prazo é detectado pelo heartbeat e reembolsado; a pasta de trabalho é limpa pela rotina `maintenance.cleanup_storage`.
- Filas: tarefas periódicas expiram se não começarem a tempo (não se acumulam) e nunca esperam atrás de renders. O `visibility_timeout` do Redis (7 h) é maior que o limite rígido dos jobs (6 h).

Para atualizar a versão, rode `git pull` e depois `docker compose up -d --build`. As migrations rodam automaticamente.

Volumes persistentes:
- `pgdata`: banco.
- `redisdata`: fila.
- `storage`: mídias, quando `STORAGE_PROVIDER=local`.
- `work`: arquivos temporários de render e o agendamento do beat.

Faça backup diário de `pgdata`, com `pg_dump`, e de `storage`, caso não use R2.

## 4. Proxy reverso (exemplo Caddy)
```
seudominio.com.br {
    reverse_proxy frontend:3000
}
api.seudominio.com.br {
    request_body max_size 2GB
    reverse_proxy api:8000
}
```
- O WebSocket do bate-papo e das notificações (`/api/v1/chat/ws`) passa pelo mesmo host da API. Com Nginx, configure `proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";`.
- Mantenha `TRUSTED_PROXY_HOPS` igual ao número real de proxies. Um valor maior permite falsificar o IP via `X-Forwarded-For` e burlar o rate limit.
- Não exponha as portas 5432 e 6379 publicamente.

## 5. Escala
- API: ajuste `WEB_CONCURRENCY` (workers do uvicorn) ou rode réplicas do serviço `api`. O realtime usa Redis pub/sub entre réplicas.
- Worker: ajuste `WORKER_CONCURRENCY` ou rode réplicas de `worker`. Os renders usam FFmpeg e consomem CPU.
- Armazenamento: `STORAGE_PROVIDER=local` só com volume compartilhado entre API e workers (`STORAGE_LOCAL_SHARED=true`, como no compose). Em hospedagem gerenciada (Render/Railway) use `STORAGE_PROVIDER=r2`: a API recusa subir em produção com disco local não compartilhado. Arquivos de projetos excluídos são apagados após `PROJECT_FILE_RETENTION_DAYS` (7), exceto os publicados na comunidade/YouTube.
- Beat: **somente 1 instância**.

## 6. Monitoramento
- Liveness: `GET /api/v1/health`. É o healthcheck do container.
- Readiness: `GET /api/v1/health/ready`, que testa o banco e devolve `503` se ele estiver indisponível. Use no balanceador.
- Toda resposta traz `X-Request-ID`. Erros 500 devolvem esse mesmo id ao cliente, para cruzar com os logs.
- Tarefas periódicas do beat:
  - Reaper de jobs travados: libera créditos reservados.
  - Limpeza de anexos órfãos do chat.
  - Expiração de assinaturas canceladas.
  - Sincronização dos canais do YouTube conectados.

## 7. Integrações que dependem de credenciais
Sem credenciais, o recurso fica **indisponível**: a API responde 503 com uma mensagem clara e nunca simula sucesso. O status de cada provedor aparece em `GET /api/v1/system/config` e no painel admin.

| Recurso | Variáveis | Sem credencial |
|---|---|---|
| Roteiros por IA (Vídeo 3D) | `AI_PROVIDER_MODE=live`, `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY` | geração bloqueada, sem cobrança |
| Transcrição (AI Clips, legenda karaokê) | `TRANSCRIPTION_PROVIDER=deepgram`, `DEEPGRAM_API_KEY`, `USD_BRL_RATE` (tarifa em `DEEPGRAM_USD_PER_MINUTE`) | AI Clips indisponível, sem cobrança |
| Narração (Estúdio YouTube, Vídeo 3D) | `TTS_PROVIDER=polly`, `POLLY_ACCESS_KEY_ID`, `POLLY_SECRET_ACCESS_KEY` (usuário IAM exclusivo, só `polly:SynthesizeSpeech`), `POLLY_REGION=us-east-1`, `USD_BRL_RATE` (tarifa em `POLLY_USD_PER_MILLION_CHARS`) | narração indisponível, sem cobrança |
| Imagens (cenas, thumbnails, Vídeo 3D) | `IMAGE_PROVIDER=gemini`, `GEMINI_API_KEY` (projeto com faturamento ativo), `GEMINI_IMAGE_MODEL=gemini-nano-banana-2.1`, `GEMINI_IMAGE_SIZE=1K`, `USD_BRL_RATE` | imagens indisponíveis, sem cobrança |
| Animação com IA (cenas marcadas no Vídeo 3D, cenas "vídeo" do Estúdio YouTube) | `ANIMATION_PROVIDER=runway`, `RUNWAY_API_KEY` (portal de desenvolvedor da Runway), `RUNWAY_VIDEO_MODEL=gen4_turbo`, `USD_BRL_RATE` | cenas animadas indisponíveis, sem cobrança; cenas sem animação seguem com zoom suave |
| Pagamentos (pacotes, Pix, boleto, cartão, assinaturas, upgrade) | `PAYMENT_PROVIDER=asaas`, `ASAAS_API_KEY`, `ASAAS_API_URL`, `ASAAS_ENV`, `ASAAS_WEBHOOK_TOKEN`, `ASAAS_ALLOW_PRODUCTION` (produção), `ASAAS_AUTO_REFUND` | compras e assinaturas indisponíveis |
| Pagamentos legados (Mercado Pago) | `PAYMENT_PROVIDER=mercadopago`, `MERCADOPAGO_ACCESS_TOKEN`, `MERCADOPAGO_WEBHOOK_SECRET` | substituído pelo Asaas; mantido só por compatibilidade |
| Estúdio YouTube: Caçador de Ideias | `YOUTUBE_API_KEY` (chave de API restrita à YouTube Data API v3); opcionais `YOUTUBE_DAILY_QUOTA`, `YOUTUBE_SEARCHES_PER_USER_DAY`, `YOUTUBE_SEARCH_CACHE_SECONDS` | pesquisa indisponível (ideias salvas continuam) |
| Estúdio YouTube: conectar canais | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `TOKEN_ENCRYPTION_KEY` (pacote `cryptography`) | conexão de canais indisponível |
| Importação por link (YouTube / clipes da Twitch) | `MEDIA_IMPORT_PROVIDER=ytdlp` (pacote `yt-dlp`, já no `requirements.txt`); opcional `TWITCH_CLIENT_ID`/`TWITCH_CLIENT_SECRET` | opção indisponível (upload pelo computador continua funcionando) |
| Storage em nuvem | `STORAGE_PROVIDER=r2`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | usa o volume local `storage` |

### Asaas (gateway principal)
1. **Sandbox primeiro.** Use `ASAAS_ENV=sandbox`, `ASAAS_API_URL=https://api-sandbox.asaas.com/v3` e a chave da conta Sandbox. A API não sobe se a chave e o ambiente não combinarem (`config.asaas_errors`).
2. Gere um token de webhook **exclusivo** (32 a 255 caracteres, diferente da chave da API) em `ASAAS_WEBHOOK_TOKEN`.
3. No painel do Asaas, configure o webhook apontando para `https://api.seudominio.com.br/api/v1/payments/webhook/asaas`, com o mesmo token de autenticação, para os eventos de cobrança (`PAYMENT_*`) e de assinatura (`SUBSCRIPTION_*`).
4. O status de cada cobrança é **sempre reconsultado na API do Asaas**; o conteúdo do webhook não libera créditos. Eventos são deduplicados e o worker `billing` reconcilia pendências a cada 30 min.
5. **Produção** só com autorização explícita: `ASAAS_ENV=production`, `ASAAS_API_URL=https://api.asaas.com/v3`, chave de produção e `ASAAS_ALLOW_PRODUCTION=true`. Com `ENV=production`, Sandbox e `PAYMENT_PROVIDER=mock` são recusados.
6. Detalhes do fluxo, estornos e reconciliação: [FINANCEIRO.md](FINANCEIRO.md). Homologação no Sandbox real: **pendente**.

### Mercado Pago (legado)
Substituído pelo Asaas; o código e o webhook continuam disponíveis só por compatibilidade com pagamentos antigos.
1. Em Suas integrações → aplicação → Credenciais de produção, copie o Access Token para `MERCADOPAGO_ACCESS_TOKEN`.
2. Em Webhooks → Configurar notificações:
   - URL: `https://api.seudominio.com.br/api/v1/payments/webhook/mercadopago`.
   - Eventos: **Pagamentos**, **Planos e assinaturas** (`subscription_preapproval`) e **Pagamentos recorrentes** (`subscription_authorized_payment`).
3. Copie a assinatura secreta para `MERCADOPAGO_WEBHOOK_SECRET`. Notificações com assinatura inválida são rejeitadas.
4. O status de um pagamento é sempre consultado na API do Mercado Pago; o conteúdo do webhook nunca é usado como fonte. Créditos são lançados uma única vez por pagamento ou cobrança, com idempotência.

### Google OAuth (Estúdio YouTube)
1. No Google Cloud Console, crie um projeto e ative a **YouTube Data API v3**.
2. Configure a tela de consentimento OAuth (tipo Externo), com domínio, política de privacidade e termos. Escopo usado nesta etapa: `https://www.googleapis.com/auth/youtube.readonly`. O envio de vídeos pedirá `youtube.upload` depois, por autorização incremental, só quando o usuário for publicar.
3. Crie um **ID do cliente OAuth** do tipo "Aplicativo da Web". URI de redirecionamento autorizado: `https://api.seudominio.com.br/api/v1/youtube/oauth/callback` (ou defina `GOOGLE_OAUTH_REDIRECT_URI`).
4. Preencha `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET`, e gere `TOKEN_ENCRYPTION_KEY` com `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Guarde essa chave: sem ela, os tokens salvos não podem ser lidos e os usuários precisam reconectar.
5. Enquanto o app estiver em modo "Teste" no Google, só os usuários de teste cadastrados conseguem conectar. Para publicar o app, o Google exige verificação dos escopos sensíveis. Projetos de API não auditados pelo YouTube enviam vídeos apenas como privados.
- Os tokens ficam criptografados no banco (`youtube_channel_credentials`) e nunca são enviados ao frontend. O fluxo usa `state` assinado e ligado ao usuário, além de PKCE.
- Desconectar apaga as credenciais e revoga o token no Google. Canais com autorização expirada ficam como "Reconexão necessária" e o usuário recebe uma notificação.
- O beat sincroniza a cada hora os canais ativos que não foram atualizados nas últimas 6 h (1 unidade de cota por canal).

### Caçador de Ideias (YouTube Data API)
- Crie uma **chave de API** no mesmo projeto do Google Cloud e restrinja-a à YouTube Data API v3. A chave fica só no servidor.
- Custo de cada pesquisa nova: `search.list` (100) + `videos.list` (1) + `channels.list` (1) = 102 unidades. Resultados iguais ficam em cache (`YOUTUBE_SEARCH_CACHE_SECONDS`, padrão 6 h) e não consomem cota.
- `YOUTUBE_DAILY_QUOTA` (padrão 9000) limita o total diário de todas as pesquisas e reserva parte da cota padrão de 10.000 para canais e publicações. `YOUTUBE_SEARCHES_PER_USER_DAY` limita cada usuário.
- Métricas que a API não fornece, como inscritos ocultos ou curtidas desativadas, aparecem como indisponíveis. O Índice de Oportunidade usa só os dados disponíveis e explica cada fator. Ele não é garantia de resultado.
- A análise por IA de um vídeo de referência usa o mesmo LLM dos roteiros e cobra `PRICE_YT_IDEA_ANALYSIS` da carteira, com reembolso automático em caso de falha técnica.
- Estilos personalizados: a análise da referência usa o mesmo LLM (com visão) e cobra `PRICE_YT_STYLE_ANALYSIS`. Referências em vídeo exigem FFmpeg para extrair quadros; sem FFmpeg, apenas imagens são aceitas.

### Produção de vídeos (Estúdio YouTube)
- Roteiro, ferramentas de roteiro e metadados usam o LLM configurado (`ANTHROPIC_API_KEY`); custos em `PRICE_YT_SCRIPT_TOOL` e demais `PRICE_YT_*` (editáveis no admin).
- Narração e imagens das cenas exigem provedores reais de TTS e imagem; sem eles a API responde 503 (provedor não configurado) em produção.
- A montagem do vídeo, trilhas e referências em vídeo exigem FFmpeg no worker Celery. O render nunca acontece no navegador.
- Só cenas alteradas são regeneradas e cobradas; a narração é reaproveitada quando texto e voz não mudam.

### Publicação no YouTube
- Usa o mesmo OAuth do Google; o escopo `youtube.upload` é pedido por autorização incremental só quando o usuário vai publicar. Inclua esse escopo na tela de consentimento do Google Cloud.
- Projetos de API não auditados pelo Google enviam vídeos restritos como privados. Para publicar como público/não listado é preciso concluir a auditoria da YouTube API Services.
- Cota: `YOUTUBE_UPLOAD_DAILY_QUOTA`, `YOUTUBE_UPLOAD_QUOTA_COST` e `YOUTUBE_THUMBNAIL_QUOTA_COST` (confira os custos vigentes na documentação do Google). A cota é do projeto e é compartilhada com o Caçador de Ideias (`YOUTUBE_DAILY_QUOTA`); a soma não deve passar do limite liberado.
- O Celery beat precisa rodar `youtube.process_publications` (a cada minuto): libera agendamentos confirmados e retoma envios interrompidos.
- Thumbnails personalizadas exigem canal verificado; se o YouTube recusar, o vídeo é publicado e o aviso aparece na fila.
- Publicar não consome créditos da carteira.

### Analytics dos canais
- Ative a YouTube Analytics API no projeto do Google Cloud e inclua os escopos `yt-analytics.readonly` e, se for exibir receita, `yt-analytics-monetary.readonly` na tela de consentimento. Ambos são pedidos por autorização incremental, só quando o usuário abre o Analytics.
- O Celery beat roda `youtube.sync_analytics` de hora em hora e sincroniza canais autorizados a cada 12 h (janela de 365 dias, top 50 vídeos por período e catálogo de até 200 envios). A sincronização manual é limitada a 1 a cada 10 min por canal.
- Produção em lote: os vídeos de cada lote são produzidos um por vez, cada um como tarefa independente com reserva própria de créditos. O fim de cada job enfileira `youtube.batch_advance`; o beat roda `youtube.batch_tick` a cada minuto para retomar lotes travados.
- Cenas do tipo "Animação (Criar Vídeo 3D)" usam o mesmo provedor de animação do módulo 3D (`ANIMATION_PROVIDER`). Sem ele configurado, a produção é bloqueada antes de qualquer cobrança. A migração 0013 libera publicações do Estúdio YouTube na Comunidade e cria a categoria "Vídeos para YouTube" em bases já semeadas.
- Métricas sem fonte oficial aparecem como indisponíveis; a receita só é exibida para canais monetizados com a permissão financeira.

### Importação por link — termos das plataformas
- Só é importado conteúdo **público ou não listado**, sem login, sem DRM, sem lives em andamento, sem vídeos com restrição de idade ou exclusivos para membros. Da Twitch, apenas **clipes** (VODs e canais são recusados com explicação).
- O usuário precisa declarar que é titular do conteúdo ou tem autorização (registrado no vídeo importado: `meta.rights_confirmed_at`, `source_url`).
- Os Termos do YouTube restringem o download de vídeos sem autorização do titular e não há API oficial de download; a responsabilidade pelo uso autorizado é do operador e do usuário. Se preferir não oferecer a opção, use `MEDIA_IMPORT_PROVIDER=none`.
- O YouTube pode bloquear downloads automatizados vindos de IPs de datacenter; nesse caso o usuário recebe a mensagem e pode enviar o arquivo pelo computador. Mantenha o `yt-dlp` atualizado.

### Cloudflare R2
Crie um bucket privado e um token de API com permissão de leitura e escrita nesse bucket. As mídias são servidas por URLs assinadas, com validade de `SIGNED_URL_TTL_SECONDS`.

## 8. Desenvolvimento local, workers, migrations e testes

Backend (Python 3.12):

```bash
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt   # Linux/macOS: .venv/bin/pip
cp .env.example .env                       # preencha só o que for usar; sem chaves, os provedores ficam "aguardando configuração"
.venv/Scripts/alembic upgrade head          # migrations (use "alembic downgrade -1" para desfazer a última)
.venv/Scripts/uvicorn app.main:app --reload --port 8000
```

Workers (exigem Redis em `REDIS_URL`). Em desenvolvimento, `CELERY_TASK_ALWAYS_EAGER=true` executa as tarefas na própria API, sem worker:

```bash
celery -A app.workers.celery_app worker -Q default --loglevel INFO
celery -A app.workers.celery_app worker -Q maintenance --concurrency 2 --loglevel INFO  # rotinas e publicações agendadas
celery -A app.workers.celery_app worker -Q billing --concurrency 1 --loglevel INFO   # reconciliação de pagamentos
celery -A app.workers.celery_app beat --loglevel INFO      # agendamentos, publicações, analytics e lotes
```

Testes (SQLite temporário, provedores de demonstração e chamadas externas simuladas; nada sai para a rede):

```bash
cd backend && .venv/Scripts/python -m pytest -q
cd frontend && npm ci && npx tsc --noEmit && npx eslint . && npm run build
```

`AI_PROVIDER_MODE=mock` usa provedores de demonstração, sempre marcados como "demonstração" na interface. Eles nunca substituem uma integração real em produção. Nenhuma integração deve ser considerada pronta antes de testada com credenciais válidas.

## 9. Checklist pós-deploy
- [ ] `GET /api/v1/health/ready` retorna `200`.
- [ ] O log da API não mostra avisos de provedor mock.
- [ ] Cadastro, login e logout funcionam via HTTPS. O cookie `access_token` tem as flags `Secure` e `HttpOnly`.
- [ ] O primeiro administrador foi promovido diretamente no banco: `UPDATE users SET role='admin' WHERE email='...';`.
- [ ] Uma compra real de baixo valor (somente após autorização) credita a carteira uma única vez, e o webhook do Asaas aparece em `/admin/pagamentos`.
- [ ] `/admin/financeiro` mostra o worker de cobrança ativo (heartbeat recente) e a reconciliação rodando.
- [ ] O bate-papo conecta pelo WebSocket através do proxy.
