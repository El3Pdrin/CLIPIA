# Integrações externas

Como cada serviço externo está integrado ao CLIPIA, onde está o código e em que estado está. Para criar uma integração nova, siga o [guia de nova integração](GUIA_NOVA_INTEGRACAO.md).

> **Estado geral:** todas as integrações abaixo têm **código real** e **testes automatizados com respostas simuladas** (sem rede). **Nenhuma foi validada com credenciais reais** até o commit `b8af120`. Código pronto ≠ integração validada.

## 1. Seleção de provedores

- `backend/app/core/config.py:Settings.provider(kind)`: se `<KIND>_PROVIDER` estiver definido, ele vence; senão `AI_PROVIDER_MODE=mock` (**padrão**) devolve `mock`, e `live` devolve `anthropic` para o LLM e `none` (aguardando configuração) para os demais.
- `backend/app/providers/registry.py` instancia o provedor (`get_llm`, `get_image`, `get_animation`, `get_tts`, `get_transcription`, `get_media_import`, `get_storage`, `get_payment`).
- O admin pode desligar um provedor (`PUT /api/v1/admin/providers/{kind}` → `provider_configs.enabled`); `registry.assert_enabled` bloqueia antes de cobrar.
- Status público: `GET /api/v1/system/config` (sem segredos).
- Em produção, job com provedor mock é recusado (`jobs.create_job`) e a API não sobe se um provedor real for escolhido sem chave (`production_errors`).

| Tipo | Valores aceitos | Variável |
|---|---|---|
| LLM | `anthropic`, `mock` | `LLM_PROVIDER` |
| Imagem | `gemini`, `mock`, `none` | `IMAGE_PROVIDER` |
| Animação | `runway`, `mock`, `none` | `ANIMATION_PROVIDER` |
| Voz (TTS) | `polly`, `mock`, `none` | `TTS_PROVIDER` |
| Transcrição | `deepgram`, `mock`, `none` | `TRANSCRIPTION_PROVIDER` |
| Importação por link | `ytdlp`, `mock`, `none` | `MEDIA_IMPORT_PROVIDER` |
| Armazenamento | `local`, `r2` | `STORAGE_PROVIDER` |
| Pagamento | `asaas`, `mercadopago`, `mock` | `PAYMENT_PROVIDER` |

## 2. Anthropic (Claude) — LLM

| Item | Detalhe |
|---|---|
| Código | `backend/app/providers/llm.py:AnthropicLLM` (SDK oficial `anthropic`) |
| Usos | Roteiro do Vídeo 3D; detecção de momentos (AI Clips); roteiro, ferramentas de roteiro e metadados do YouTube; análise de vídeo de referência; análise de estilo por imagens |
| Modelo | `ANTHROPIC_MODEL` (padrão `claude-opus-5-5`), `ANTHROPIC_EFFORT` (padrão `medium`); saída em JSON estruturado validada por schema |
| Variáveis | `LLM_PROVIDER`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `ANTHROPIC_EFFORT` |
| Erros | Recusa do modelo → `UserInputError` (`llm_refusal`); resposta cortada ou JSON inválido → `ProviderError` |
| Retries/timeout | SDK com 2 novas tentativas, timeout de 300 s |
| Custo | Tokens de `usage` × tabela de custos de modelos cadastrada pelo admin (`MODEL_COSTS`, `cost_engine.llm_cost_cents`). Sem cadastro, custo registrado = 0 |
| Mock | `MockLLM` |

## 3. Deepgram — transcrição

| Item | Detalhe |
|---|---|
| Código | `backend/app/providers/deepgram.py:DeepgramTranscription` (httpx) |
| Uso | AI Clips: texto com tempo de cada palavra → legenda karaokê (`media/ffmpeg.py:write_ass_karaoke`) |
| Requisição | `POST https://api.deepgram.com/v1/listen`, `Authorization: Token <chave>`, áudio MP3 extraído com FFmpeg; parâmetros `model=nova-3`, `language` (padrão pt-BR), `smart_format`, `utterances` |
| Variáveis | `TRANSCRIPTION_PROVIDER=deepgram`, `DEEPGRAM_API_KEY`, `DEEPGRAM_MODEL`, `DEEPGRAM_TIMEOUT_SECONDS` (900), `DEEPGRAM_USD_PER_MINUTE` (0,0043), `USD_BRL_RATE` |
| Retries | 3 tentativas em erro de conexão e HTTP 429/502/503; **não** repete timeout após envio nem 504 (limite de 10 min de processamento) |
| Custo | Duração faturada × tarifa × câmbio |
| Dependência | FFmpeg (extração de áudio) |
| Testes | `backend/tests/test_transcription_deepgram.py` |

## 4. Amazon Polly (Neural) — narração

| Item | Detalhe |
|---|---|
| Código | `backend/app/providers/polly.py:PollyTTS` (boto3) |
| Usos | Narração do Vídeo 3D e do Estúdio YouTube; prévia de voz; catálogo `GET /youtube/productions/voices` |
| Detalhes | Motor `neural`, MP3 24 kHz, textos divididos em blocos de até 2800 caracteres; vozes pt-BR (Camila, Vitória, Thiago), pt-PT, en-US, es-ES, es-MX, es-US |
| Variáveis | `TTS_PROVIDER=polly`, `POLLY_ACCESS_KEY_ID`, `POLLY_SECRET_ACCESS_KEY` (usuário IAM só com `polly:SynthesizeSpeech`), `POLLY_REGION` (`us-east-1`), `POLLY_USD_PER_MILLION_CHARS` (16) |
| Retries/timeout | botocore `standard`, 3 tentativas; conexão 10 s, leitura 60 s |
| Custo | `RequestCharacters` × tarifa × câmbio |
| Idioma sem voz | Recusado **antes** de cobrar (`registry.assert_tts_language`) |
| Testes | `backend/tests/test_tts_polly.py` |

## 5. Google Gemini ("Nano Banana") — imagens

| Item | Detalhe |
|---|---|
| Código | `backend/app/providers/gemini_image.py:GeminiImage` (httpx, Interactions API `v1beta/interactions`) |
| Usos | Imagem de cada cena (3D e YouTube) e thumbnails por IA |
| Modelo | `GEMINI_IMAGE_MODEL=gemini-nano-banana-2.1`, `GEMINI_IMAGE_SIZE=1K`, `store=false` |
| Personagens | Até 4 imagens de referência, cada uma precedida do nome do personagem (`characters.reference_paths`) |
| Variáveis | `IMAGE_PROVIDER=gemini`, `GEMINI_API_KEY`, `GEMINI_IMAGE_MODEL`, `GEMINI_IMAGE_SIZE`, `GEMINI_API_REVISION`, `GEMINI_IMAGE_TIMEOUT_SECONDS` (300), `GEMINI_USD_PER_MILLION_INPUT` / `_OUTPUT_TEXT` / `_OUTPUT_IMAGE` |
| Erros | 3 tentativas em 429/500/503 (exceto cota esgotada); 402 → `provider_billing`; bloqueio de segurança → `content_policy` |
| Custo | `usage` da resposta por modalidade; sem `usage`, valor de referência (~1120 tokens por imagem 1K) |
| Testes | `backend/tests/test_image_gemini.py` |

## 6. Runway — animação por IA

| Item | Detalhe |
|---|---|
| Código | `backend/app/providers/runway.py:RunwayAnimation` + `backend/app/services/animation.py` |
| Usos | Cenas marcadas "Animar com IA" no Vídeo 3D; cenas do tipo "vídeo" no Estúdio YouTube |
| API | `POST https://api.dev.runwayml.com/v1/image_to_video` (`X-Runway-Version: 2024-11-06`, `Authorization: Bearer`), consulta `GET /v1/tasks/{id}` a cada 5 s, cancelamento `DELETE /v1/tasks/{id}` |
| Parâmetros | Modelo `gen4_turbo` (único aceito), duração inteira 2–10 s, proporções 16:9 (1280:720), 9:16 (720:1280), 1:1 (960:960); imagem como data URI JPEG ≤ 5 MB; prompt de movimento ≤ 1000 caracteres |
| Variáveis | `ANIMATION_PROVIDER=runway`, `RUNWAY_API_KEY`, `RUNWAY_API_VERSION`, `RUNWAY_VIDEO_MODEL`, `RUNWAY_CREDITS_PER_SECOND` (5), `RUNWAY_USD_PER_CREDIT` (0,01), `RUNWAY_TASK_TIMEOUT_SECONDS` (900), `ANIMATION_POLICY_REFUSALS_PER_DAY` (3) |
| Fluxo assíncrono | O id da tarefa é gravado **antes** da espera (`on_task`). Ao estourar o prazo: tarefa ainda na fila é cancelada; tarefa em execução fica `animation_timeout` e pode ser **retomada** (`resume`) na próxima tentativa, sem nova cobrança do fornecedor |
| Retries | Criação repetida só em erro de conexão e 429; resposta incerta após envio → `animation_uncertain` (custo estimado registrado; não reenvia) |
| Recusa de conteúdo | `SAFETY*` → `content_policy`; a Runway cobra, então o custo é registrado; após 3 recusas em 24 h o usuário fica bloqueado para novas animações (`animation.assert_refusal_limit`; 0 desliga) |
| Download | Só https, até 200 MB, sem enviar a chave ao CDN; valida o cabeçalho MP4 e o ffprobe quando disponível |
| Custo | `cost.credits` da tarefa, senão `estimatedCost`, senão segundos × 5 créditos Runway × US$ 0,01 × câmbio |
| Reaproveitamento | Segmentos pagos ficam guardados ocultos (`video_assets` `anim_cache`, 7 dias; pendentes 24 h) e são reutilizados se o job falhar; limpeza na tarefa `maintenance.cleanup_storage` |
| Render | O último quadro fica congelado até o fim da cena (`tpad` em `media/ffmpeg.py`) |
| Testes | `backend/tests/test_animation_runway.py` |

## 7. Asaas — pagamentos (gateway principal)

| Item | Detalhe |
|---|---|
| Código | `backend/app/providers/asaas.py:AsaasProvider`, `backend/app/services/payments.py`, `backend/app/services/subscriptions.py` |
| Meios | Pix (QR Code e copia-e-cola consultados em `/payments/{id}/pixQrCode`), boleto e cartão (página do Asaas; dados de cartão não passam pelo CLIPIA), assinaturas mensais e anuais |
| Variáveis | `PAYMENT_PROVIDER=asaas`, `ASAAS_API_KEY`, `ASAAS_API_URL`, `ASAAS_ENV` (`sandbox`/`production`), `ASAAS_WEBHOOK_TOKEN`, `ASAAS_USER_AGENT`, `ASAAS_ALLOW_PRODUCTION`, `ASAAS_AUTO_REFUND` |
| Webhook | `POST /api/v1/payments/webhook/asaas`; cabeçalho `asaas-access-token` comparado em tempo constante; eventos `PAYMENT_*` e `SUBSCRIPTION_*` (`UPDATED`, `INACTIVATED`, `DELETED`); dedupe por id; status sempre reconsultado na API; falha temporária → 503 |
| Reconciliação | `payments.reconcile` a cada 30 min (fila `billing`), backoff de 30 min a 24 h, fila manual após 8 tentativas |
| Travas | Sandbox exige `https://api-sandbox.asaas.com/v3`; chave e ambiente precisam combinar; produção exige `ASAAS_ALLOW_PRODUCTION=true` |
| Detalhes do fluxo financeiro | [FINANCEIRO.md](FINANCEIRO.md) |
| Testes | `test_asaas.py`, `test_asaas_recovery.py`, `test_asaas_out_of_order.py`, `test_asaas_idempotency_backoff.py`, `test_asaas_refunds.py`, `test_billing_monitor.py` |
| Validação real | Homologação no Sandbox real **não confirmada** |

**Mercado Pago** (`backend/app/providers/payment.py:MercadoPagoProvider`): legado, substituído pelo Asaas. Código e webhook (`/payments/webhook/mercadopago`, assinatura `x-signature`) mantidos; pagamentos antigos ficam somente leitura; sem boleto e sem upgrade. **Mock** (`MockPaymentProvider`): QR Code falso, só para desenvolvimento; proibido em produção.

## 8. Google / YouTube

| Item | Detalhe |
|---|---|
| Código | `backend/app/services/youtube.py` (OAuth com `state` + PKCE, tokens criptografados com Fernet), `youtube_ideas.py` (Data API), `youtube_publish.py` (upload resumível), `youtube_analytics.py` (Analytics API) |
| Escopos | `youtube.readonly`; incrementais `youtube.upload`, `yt-analytics.readonly`, `yt-analytics-monetary.readonly` |
| Variáveis | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI`, `TOKEN_ENCRYPTION_KEY`, `YOUTUBE_API_KEY`, `YOUTUBE_DAILY_QUOTA`, `YOUTUBE_SEARCHES_PER_USER_DAY`, `YOUTUBE_SEARCH_CACHE_SECONDS`, `YOUTUBE_UPLOAD_*` |
| Regras | Publicação só após confirmação explícita (`fingerprint`); projeto Google não auditado publica como privado; analytics sem números estimados |
| Configuração | [DEPLOY.md §7](DEPLOY.md#7-integrações-que-dependem-de-credenciais) |

## 9. Outras integrações

| Integração | Código | Variáveis | Observações |
|---|---|---|---|
| yt-dlp (+ Twitch Helix) | `providers/media_import.py`, `services/media_import.py` | `MEDIA_IMPORT_PROVIDER`, `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET` | Só vídeos públicos/não listados; recusa playlist, live, +18, DRM; usuário declara direitos. Risco de bloqueio por IP de datacenter e de termos de uso |
| Cloudflare R2 | `providers/storage.py:R2Storage` | `STORAGE_PROVIDER=r2`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | URLs pré-assinadas |
| SMTP | `services/mailer.py` | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | SSL na 465, STARTTLS nas demais; sem SMTP fora de produção o e-mail vai só para o log |
| FFmpeg | `media/ffmpeg.py` | `FFMPEG_BIN`, `FFPROBE_BIN`, `FFMPEG_DISABLED` | Obrigatório para render, extração de áudio, merge do yt-dlp e quadros de estilo. **Render real nunca executado nos testes** (FFmpeg desligado) |

## 10. Mocks

`backend/app/providers/media_ai.py` e `llm.py:MockLLM`: imagem com texto "MOCK", narração silenciosa, transcrição "[MOCK] trecho N", animação sem vídeo (zoom simples), importação com vídeo de teste. Renders simulados recebem marca d'água "MOCK"/"DEMONSTRAÇÃO" e os arquivos ficam com `is_mock=True` (selo "demonstração" na interface). **Mocks nunca contam como integração real.**
