# Referência completa de endpoints

> Gerada a partir das rotas registradas na aplicação FastAPI (`backend/app/main.py`) no commit-base `b8af120`. Para regenerar, importe `app.main.app` e percorra `app.routes`. A especificação interativa completa (parâmetros, tipos e respostas) fica em `/docs` e `/openapi.json` quando `DOCS_ENABLED` está ativo (padrão fora de produção).

Prefixo de todas as rotas: `/api/v1`. Convenções (autenticação, erros, idempotência) em [API.md](API.md).

Total: **233** rotas (inclui o WebSocket `/chat/ws`).

**Colunas:** *Acesso* — `público` (sem login), `usuário` (sessão válida), `admin` (papel admin); `+Idem` = aceita o header `Idempotency-Key` (operações cobradas ou que criam recursos). *Query* = parâmetros de URL. *Corpo* = schema Pydantic do corpo (em `backend/app/schemas.py` ou no próprio arquivo de rotas); `UploadFile`/`str` = multipart/form. *Resposta* = `response_model`, quando declarado. *Função* = função que atende a rota no arquivo indicado.


## Sistema (main)

Arquivo: `backend/app/main.py` — 1 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| GET | `/health/ready` | público | — | — | — | `ready` |

## Autenticação e perfil

Arquivo: `backend/app/api/auth.py` — 10 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| POST | `/auth/register` | público | — | RegisterIn | AuthOut | `register` |
| POST | `/auth/email/verify` | público | — | VerifyEmailIn | — | `verify_email` |
| POST | `/auth/email/resend` | usuário | — | — | — | `resend_email` |
| POST | `/auth/login` | público | — | LoginIn | AuthOut | `login` |
| POST | `/auth/logout` | público | — | — | — | `logout` |
| GET | `/auth/me` | usuário | — | — | MeOut | `me` |
| POST | `/auth/password/forgot` | público | — | ForgotIn | — | `forgot` |
| POST | `/auth/password/reset` | público | — | ResetIn | — | `reset` |
| PATCH | `/users/me` | usuário | — | ProfileUpdateIn | MeOut | `update_me` |
| POST | `/users/me/password` | usuário | — | ChangePasswordIn | — | `change_password` |

## Conta, créditos, pagamentos, projetos, arquivos, personagens e notificações

Arquivo: `backend/app/api/user_routes.py` — 47 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| GET | `/health` | público | — | — | — | `health` |
| GET | `/system/config` | público | — | — | — | `system_config` |
| GET | `/credits/wallet` | usuário | — | — | WalletOut | `wallet` |
| GET | `/credits/transactions` | usuário | limit, offset, kind, tool | — | — | `transactions` |
| GET | `/subscriptions/plans` | público | — | — | list | `list_plans` |
| GET | `/subscriptions/free-plan` | público | — | — | — | `free_plan` |
| GET | `/subscriptions/me` | usuário | — | — | — | `my_subscription` |
| POST | `/subscriptions` | usuário +Idem | — | SubscribeIn | — | `subscribe` |
| POST | `/subscriptions/change-plan` | usuário +Idem | — | ChangePlanIn | — | `change_plan` |
| GET | `/subscriptions/upgrade-quote` | usuário | plan_id | — | — | `upgrade_quote` |
| POST | `/subscriptions/upgrade` | usuário +Idem | — | UpgradeIn | — | `upgrade` |
| GET | `/access` | usuário | — | — | — | `my_access` |
| POST | `/subscriptions/cancel` | usuário | — | — | — | `cancel_subscription` |
| POST | `/subscriptions/mock-charge` | usuário | — | — | — | `mock_subscription_charge` |
| GET | `/credits/packages` | público | — | — | list | `list_packages` |
| GET | `/credits/pricing` | público | — | — | PricingOut | `get_pricing` |
| POST | `/credits/factory-quote` | usuário | — | FactoryQuoteIn | — | `factory_quote` |
| POST | `/payments/checkout` | usuário +Idem | — | CheckoutIn | PaymentOut | `checkout` |
| GET | `/payments/billing-profile` | usuário | — | — | — | `billing_profile` |
| GET | `/payments` | usuário | — | — | list | `my_payments` |
| GET | `/payments/{payment_id}` | usuário | — | — | PaymentOut | `get_payment` |
| POST | `/payments/{payment_id}/mock-approve` | usuário | — | — | PaymentOut | `mock_approve` |
| POST | `/payments/webhook/mercadopago` | público | — | — | — | `mp_webhook` |
| POST | `/payments/webhook/asaas` | público | — | — | — | `asaas_webhook` |
| GET | `/users/me/stats` | usuário | — | — | — | `my_stats` |
| GET | `/projects` | usuário | type, status, published, youtube, has_script, limit, offset | — | — | `list_projects` |
| GET | `/library/assets` | usuário | category, limit, offset | — | — | `library_assets` |
| POST | `/projects` | usuário | — | ProjectCreateIn | ProjectOut | `create_project` |
| GET | `/projects/{project_id}` | usuário | — | — | ProjectDetailOut | `get_project` |
| PATCH | `/projects/{project_id}` | usuário | — | ProjectUpdateIn | ProjectOut | `rename_project` |
| DELETE | `/projects/{project_id}` | usuário | — | — | — | `delete_project` |
| GET | `/jobs` | usuário | limit, offset | — | — | `list_jobs` |
| GET | `/jobs/{job_id}` | usuário | — | — | JobOut | `get_job` |
| GET | `/files/{asset_id}/url` | usuário | — | — | — | `file_url` |
| GET | `/files/local` | público | key, exp, sig | — | — | `local_file` |
| GET | `/characters` | usuário | — | — | list | `list_characters` |
| POST | `/characters` | usuário | — | CharacterIn | CharacterOut | `create_character` |
| GET | `/characters/{cid}` | usuário | — | — | CharacterOut | `get_character` |
| PATCH | `/characters/{cid}` | usuário | — | CharacterIn | CharacterOut | `update_character` |
| POST | `/characters/{cid}/reference` | usuário | — | UploadFile | CharacterOut | `set_character_reference` |
| DELETE | `/characters/{cid}/reference` | usuário | — | — | CharacterOut | `delete_character_reference` |
| DELETE | `/characters/{cid}` | usuário | — | — | — | `delete_character` |
| GET | `/notifications` | usuário | limit, offset, unread_only, category | — | — | `list_notifications` |
| GET | `/notifications/preferences` | usuário | — | — | — | `get_notification_prefs` |
| PATCH | `/notifications/preferences` | usuário | — | NotificationPrefsIn | — | `update_notification_prefs` |
| POST | `/notifications/read-all` | usuário | — | — | — | `read_all` |
| POST | `/notifications/{nid}/read` | usuário | — | — | — | `read_one` |

## AI Clips e AI Video 3D

Arquivo: `backend/app/api/studio_routes.py` — 12 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| POST | `/clips/projects/{project_id}/upload` | usuário | — | UploadFile | AssetOut | `upload` |
| POST | `/clips/projects/{project_id}/import/check` | usuário | — | ImportCheckIn | ImportCheckOut | `import_check` |
| POST | `/clips/projects/{project_id}/import` | usuário +Idem | — | ImportIn | JobOut | `import_source` |
| POST | `/clips/projects/{project_id}/quote` | usuário | — | ClipsProcessIn | QuoteOut | `clips_quote` |
| POST | `/clips/projects/{project_id}/process` | usuário +Idem | — | ClipsProcessIn | JobOut | `clips_process` |
| PATCH | `/clips/clips/{scene_id}` | usuário | dry_run | ClipUpdateIn | — | `clip_update` |
| POST | `/clips/clips/{scene_id}/render` | usuário +Idem | — | — | JobOut | `clip_render` |
| POST | `/stories/projects/{project_id}/script` | usuário +Idem | — | StoryScriptIn | JobOut | `story_script` |
| PUT | `/stories/projects/{project_id}/script` | usuário | — | StoryScriptUpdateIn | ProjectDetailOut | `story_script_update` |
| POST | `/stories/projects/{project_id}/quote` | usuário | — | — | QuoteOut | `story_quote` |
| POST | `/stories/projects/{project_id}/generate` | usuário +Idem | — | — | JobOut | `story_generate` |
| POST | `/stories/projects/{project_id}/edits` | usuário +Idem | — | StoryEditIn | — | `story_edit` |

## Administração (/admin)

Arquivo: `backend/app/api/admin_routes.py` — 29 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| GET | `/admin/dashboard` | admin | — | — | — | `dashboard` |
| GET | `/admin/users` | admin | q, limit, offset | — | — | `users` |
| GET | `/admin/users/{uid}` | admin | — | — | — | `user_detail` |
| POST | `/admin/users/{uid}/block` | admin | — | AdminReasonIn | — | `block` |
| POST | `/admin/users/{uid}/unblock` | admin | — | AdminReasonIn | — | `unblock` |
| POST | `/admin/users/{uid}/credits` | admin +Idem | — | AdminCreditAdjustIn | — | `adjust_credits` |
| GET | `/admin/jobs` | admin | status, limit, offset | — | — | `jobs` |
| GET | `/admin/jobs/{job_id}` | admin | — | — | — | `job_detail` |
| POST | `/admin/jobs/{job_id}/refund` | admin | — | AdminReasonIn | — | `refund_job` |
| GET | `/admin/incidents` | admin | limit | — | — | `incidents` |
| GET | `/admin/payments` | admin | status, limit | — | — | `admin_payments` |
| GET | `/admin/reconciliation/manual` | admin | limit | — | — | `reconciliation_manual` |
| POST | `/admin/reconciliation/{kind}/{rid}/retry` | admin | — | — | — | `reconciliation_retry` |
| POST | `/admin/reconciliation/{kind}/{rid}/resolve` | admin | — | AdminReasonIn | — | `reconciliation_resolve` |
| GET | `/admin/finance` | admin | — | — | — | `finance` |
| GET | `/admin/monitoring/billing` | admin | — | — | — | `billing_monitoring` |
| GET | `/admin/costs` | admin | — | — | — | `costs` |
| GET | `/admin/providers` | admin | — | — | — | `providers` |
| PUT | `/admin/providers/{kind}` | admin | — | AdminProviderUpdateIn | — | `update_provider` |
| GET | `/admin/audit-logs` | admin | limit, offset | — | — | `audit_logs` |
| POST | `/admin/announcements` | admin | — | AnnouncementIn | — | `announce` |
| GET | `/admin/reports` | admin | status, target_type, limit, offset | — | — | `reports` |
| GET | `/admin/reports/summary` | admin | — | — | — | `reports_summary` |
| POST | `/admin/reports/resolve` | admin | — | ModerationResolveIn | — | `resolve_report` |
| POST | `/admin/community/posts/{post_id}/restore` | admin | — | AdminReasonIn | — | `restore_post` |
| GET | `/admin/metrics` | admin | days | — | — | `metrics` |
| GET | `/admin/subscriptions` | admin | status, limit, offset | — | — | `admin_subscriptions` |
| GET | `/admin/pricing` | admin | — | — | — | `get_admin_pricing` |
| PUT | `/admin/pricing` | admin | — | PricingUpdateIn | — | `update_pricing` |

## Comunidade

Arquivo: `backend/app/api/community_routes.py` — 22 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| GET | `/community/categories` | usuário | — | — | list | `categories` |
| GET | `/community/feed` | usuário | filter, limit, offset | — | — | `feed` |
| POST | `/community/posts` | usuário | — | PostPublishIn | PostOut | `publish` |
| GET | `/community/posts/mine` | usuário | project_id | — | — | `my_posts` |
| GET | `/community/posts/{post_id}` | usuário | — | — | PostOut | `get_post` |
| PATCH | `/community/posts/{post_id}` | usuário | — | PostUpdateIn | PostOut | `update_post` |
| DELETE | `/community/posts/{post_id}` | usuário | — | — | — | `delete_post` |
| POST | `/community/posts/{post_id}/view` | usuário | — | ViewIn | — | `view` |
| POST | `/community/posts/{post_id}/like` | usuário | — | — | — | `like` |
| DELETE | `/community/posts/{post_id}/like` | usuário | — | — | — | `unlike` |
| POST | `/community/posts/{post_id}/share` | usuário | — | ShareIn | — | `share` |
| GET | `/community/posts/{post_id}/comments` | usuário | limit, offset | — | — | `comments` |
| GET | `/community/comments/{comment_id}/replies` | usuário | limit, offset | — | — | `replies` |
| POST | `/community/posts/{post_id}/comments` | usuário | — | CommentIn | CommentOut | `add_comment` |
| DELETE | `/community/comments/{comment_id}` | usuário | — | — | — | `delete_comment` |
| POST | `/community/comments/{comment_id}/like` | usuário | — | — | — | `like_comment` |
| DELETE | `/community/comments/{comment_id}/like` | usuário | — | — | — | `unlike_comment` |
| POST | `/community/reports` | usuário | — | ReportIn | — | `report` |
| GET | `/community/profiles/{username}` | usuário | — | — | PublicProfileOut | `profile` |
| GET | `/community/profiles/{username}/posts` | usuário | limit, offset | — | — | `profile_posts` |
| POST | `/community/profiles/{username}/follow` | usuário | — | — | — | `follow` |
| DELETE | `/community/profiles/{username}/follow` | usuário | — | — | — | `unfollow` |

## Bate-papo

Arquivo: `backend/app/api/chat_routes.py` — 18 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| GET | `/chat/config` | usuário | — | — | — | `config` |
| GET | `/chat/rooms` | usuário | — | — | — | `rooms` |
| POST | `/chat/rooms` | admin | — | RoomIn | — | `create_room` |
| PATCH | `/chat/rooms/{room_id}` | admin | — | RoomUpdateIn | — | `update_room` |
| DELETE | `/chat/rooms/{room_id}` | admin | — | — | — | `delete_room` |
| GET | `/chat/rooms/{room_id}/messages` | usuário | before, limit | — | — | `messages` |
| POST | `/chat/rooms/{room_id}/messages` | usuário | — | MessageIn | — | `send` |
| POST | `/chat/rooms/{room_id}/read` | usuário | — | — | — | `read` |
| GET | `/chat/rooms/{room_id}/online` | usuário | — | — | — | `online` |
| POST | `/chat/rooms/{room_id}/attachments` | usuário | — | UploadFile | — | `upload` |
| PATCH | `/chat/messages/{message_id}` | usuário | — | EditIn | — | `edit` |
| DELETE | `/chat/messages/{message_id}` | usuário | — | — | — | `delete` |
| POST | `/chat/messages/{message_id}/reactions` | usuário | — | ReactionIn | — | `react` |
| POST | `/chat/messages/{message_id}/report` | usuário | — | ChatReportIn | — | `report` |
| GET | `/chat/blocks` | usuário | — | — | — | `blocks` |
| POST | `/chat/blocks/{target_id}` | usuário | — | — | — | `block` |
| DELETE | `/chat/blocks/{target_id}` | usuário | — | — | — | `unblock` |
| WS | `/chat/ws` | usuário (cookie) | — | — | — | `websocket` |

## Estúdio YouTube — canais, ideias, moldes, estilos

Arquivo: `backend/app/api/youtube_routes.py` — 33 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| GET | `/youtube/overview` | usuário | — | — | — | `overview` |
| GET | `/youtube/channels` | usuário | — | — | — | `list_channels` |
| POST | `/youtube/channels/connect` | usuário | — | — | — | `connect_channel` |
| GET | `/youtube/oauth/callback` | público | code, state, error | — | — | `oauth_callback` |
| POST | `/youtube/channels/{channel_id}/sync` | usuário | — | — | — | `sync_channel` |
| POST | `/youtube/channels/{channel_id}/default` | usuário | — | — | — | `set_default_channel` |
| DELETE | `/youtube/channels/{channel_id}` | usuário | — | — | — | `disconnect_channel` |
| GET | `/youtube/ideas/config` | usuário | — | — | — | `ideas_config` |
| POST | `/youtube/ideas/search` | usuário | — | SearchIn | — | `ideas_search` |
| GET | `/youtube/ideas` | usuário | status, favorite | — | — | `list_ideas` |
| POST | `/youtube/ideas` | usuário | — | IdeaIn | — | `create_idea` |
| PATCH | `/youtube/ideas/{idea_id}` | usuário | — | IdeaPatch | — | `update_idea` |
| DELETE | `/youtube/ideas/{idea_id}` | usuário | — | — | — | `delete_idea` |
| GET | `/youtube/ideas/{idea_id}/analysis/quote` | usuário | — | — | QuoteOut | `analysis_quote` |
| POST | `/youtube/ideas/{idea_id}/analyze` | usuário +Idem | — | — | JobOut | `analyze_idea` |
| GET | `/youtube/templates/catalog` | usuário | — | — | — | `templates_catalog` |
| GET | `/youtube/templates` | usuário | channel_id | — | — | `list_templates` |
| POST | `/youtube/templates` | usuário | — | TemplateIn | — | `create_template` |
| GET | `/youtube/templates/{template_id}` | usuário | — | — | — | `get_template` |
| PATCH | `/youtube/templates/{template_id}` | usuário | — | TemplatePatch | — | `update_template` |
| DELETE | `/youtube/templates/{template_id}` | usuário | — | — | — | `delete_template` |
| POST | `/youtube/templates/{template_id}/duplicate` | usuário | — | — | — | `duplicate_template` |
| POST | `/youtube/templates/{template_id}/default` | usuário | — | TemplateDefaultIn | — | `default_template` |
| PUT | `/youtube/templates/{template_id}/channels` | usuário | — | TemplateChannelsIn | — | `template_channels` |
| POST | `/youtube/templates/assets` | usuário | slot | UploadFile | — | `upload_template_asset` |
| GET | `/youtube/styles` | usuário | — | — | — | `list_styles` |
| POST | `/youtube/styles/custom` | usuário | — | list, str, str | — | `create_custom_style` |
| GET | `/youtube/styles/custom/{style_id}` | usuário | — | — | — | `get_custom_style` |
| PATCH | `/youtube/styles/custom/{style_id}` | usuário | — | StylePatch | — | `update_custom_style` |
| DELETE | `/youtube/styles/custom/{style_id}` | usuário | — | — | — | `delete_custom_style` |
| GET | `/youtube/styles/custom/{style_id}/analysis/quote` | usuário | — | — | QuoteOut | `style_analysis_quote` |
| POST | `/youtube/styles/custom/{style_id}/analyze` | usuário +Idem | — | — | JobOut | `analyze_custom_style` |
| POST | `/youtube/styles/{style_key}/apply` | usuário | — | StyleApplyIn | — | `apply_style` |

## Estúdio YouTube — produção

Arquivo: `backend/app/api/youtube_production_routes.py` — 32 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| GET | `/youtube/productions` | usuário | limit, offset | — | — | `list_productions` |
| GET | `/youtube/productions/estimate` | usuário | duration_seconds | — | QuoteOut | `estimate_new` |
| GET | `/youtube/productions/voices` | usuário | language | — | — | `voices` |
| POST | `/youtube/productions` | usuário | — | ProductionIn | — | `create_production` |
| GET | `/youtube/productions/{production_id}` | usuário | — | — | — | `get_production` |
| DELETE | `/youtube/productions/{production_id}` | usuário | — | — | — | `delete_production` |
| GET | `/youtube/productions/{production_id}/quote` | usuário | step, count, scene_id | — | QuoteOut | `production_quote` |
| POST | `/youtube/productions/{production_id}/auto` | usuário +Idem | — | — | JobOut | `run_auto` |
| POST | `/youtube/productions/{production_id}/script` | usuário +Idem | — | — | JobOut | `generate_script` |
| POST | `/youtube/productions/{production_id}/script/tool` | usuário +Idem | — | ToolIn | JobOut | `script_tool` |
| PUT | `/youtube/productions/{production_id}/script` | usuário | — | ScriptEdit | — | `edit_script` |
| POST | `/youtube/productions/{production_id}/approve` | usuário | — | ApproveIn | — | `approve_step` |
| POST | `/youtube/productions/{production_id}/scenes` | usuário | — | NewSceneIn | — | `new_scene` |
| PUT | `/youtube/productions/{production_id}/scenes/order` | usuário | — | OrderIn | — | `order_scenes` |
| PATCH | `/youtube/productions/{production_id}/scenes/{scene_id}` | usuário | — | SceneIn | — | `edit_scene` |
| POST | `/youtube/productions/{production_id}/scenes/{scene_id}/duplicate` | usuário | — | — | — | `duplicate_scene` |
| DELETE | `/youtube/productions/{production_id}/scenes/{scene_id}` | usuário | — | — | — | `remove_scene` |
| POST | `/youtube/productions/{production_id}/scenes/{scene_id}/media` | usuário | — | UploadFile | — | `scene_media` |
| POST | `/youtube/productions/{production_id}/scenes/{scene_id}/regenerate` | usuário +Idem | — | — | JobOut | `regenerate_scene` |
| PATCH | `/youtube/productions/{production_id}/audio` | usuário | — | AudioSettings | — | `audio_settings` |
| POST | `/youtube/productions/{production_id}/music` | usuário | — | UploadFile | — | `upload_music` |
| POST | `/youtube/productions/{production_id}/voice-preview` | usuário | — | — | — | `voice_preview` |
| PATCH | `/youtube/productions/{production_id}/export` | usuário | — | ExportSettings | — | `export_settings` |
| POST | `/youtube/productions/{production_id}/produce` | usuário +Idem | — | — | JobOut | `produce` |
| POST | `/youtube/productions/{production_id}/thumbnails/generate` | usuário +Idem | — | ThumbGenIn | JobOut | `generate_thumbnails` |
| POST | `/youtube/productions/{production_id}/thumbnails/from-scene/{scene_id}` | usuário | — | — | — | `thumbnail_from_scene` |
| POST | `/youtube/productions/{production_id}/thumbnails/upload` | usuário | — | UploadFile | — | `thumbnail_upload` |
| PATCH | `/youtube/productions/{production_id}/thumbnails/{thumb_id}` | usuário | — | ThumbDesign | — | `thumbnail_edit` |
| POST | `/youtube/productions/{production_id}/thumbnails/{thumb_id}/select` | usuário | — | — | — | `thumbnail_select` |
| POST | `/youtube/productions/{production_id}/metadata` | usuário +Idem | — | — | JobOut | `generate_metadata` |
| PATCH | `/youtube/productions/{production_id}/metadata` | usuário | — | MetadataEdit | — | `edit_metadata` |
| POST | `/youtube/productions/{production_id}/clips` | usuário | — | — | — | `to_clips` |

## Estúdio YouTube — publicação

Arquivo: `backend/app/api/youtube_publication_routes.py` — 11 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| GET | `/youtube/publications` | usuário | view, status | — | — | `list_publications` |
| POST | `/youtube/publications` | usuário | — | CreateIn | — | `create_publication` |
| POST | `/youtube/publications/authorize-upload` | usuário | — | AuthorizeIn | — | `authorize_upload` |
| GET | `/youtube/publications/{pub_id}` | usuário | — | — | — | `get_publication` |
| PATCH | `/youtube/publications/{pub_id}` | usuário | — | PublicationPatch | — | `update_publication` |
| DELETE | `/youtube/publications/{pub_id}` | usuário | — | — | — | `delete_publication` |
| POST | `/youtube/publications/{pub_id}/review` | usuário | — | — | — | `review_publication` |
| POST | `/youtube/publications/{pub_id}/confirm` | usuário | — | ConfirmIn | — | `confirm_publication` |
| POST | `/youtube/publications/{pub_id}/cancel` | usuário | — | — | — | `cancel_publication` |
| POST | `/youtube/publications/{pub_id}/retry` | usuário | — | — | — | `retry_publication` |
| GET | `/youtube/publications/{pub_id}/history` | usuário | — | — | — | `publication_history` |

## Estúdio YouTube — analytics

Arquivo: `backend/app/api/youtube_analytics_routes.py` — 4 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| GET | `/youtube/analytics` | usuário | channel_id, period, start, end | — | — | `report` |
| GET | `/youtube/analytics/videos/{video_id}` | usuário | channel_id, period, start, end | — | — | `video_detail` |
| POST | `/youtube/analytics/sync` | usuário | — | SyncIn | — | `sync` |
| POST | `/youtube/analytics/authorize` | usuário | — | AuthorizeIn | — | `authorize` |

## Estúdio YouTube — lotes

Arquivo: `backend/app/api/youtube_batch_routes.py` — 14 rota(s)

| Método | Rota | Acesso | Query | Corpo | Resposta | Função |
|---|---|---|---|---|---|---|
| GET | `/youtube/batches` | usuário | — | — | — | `list_batches` |
| POST | `/youtube/batches/parse` | usuário | — | PreviewIn | — | `parse_list` |
| POST | `/youtube/batches` | usuário | — | BatchIn | — | `create_batch` |
| GET | `/youtube/batches/{batch_id}` | usuário | — | — | — | `get_batch` |
| PATCH | `/youtube/batches/{batch_id}` | usuário | — | BatchPatch | — | `update_batch` |
| DELETE | `/youtube/batches/{batch_id}` | usuário | — | — | — | `delete_batch` |
| POST | `/youtube/batches/{batch_id}/items` | usuário | — | ItemsIn | — | `add_items` |
| DELETE | `/youtube/batches/{batch_id}/items/{item_id}` | usuário | — | — | — | `remove_item` |
| PUT | `/youtube/batches/{batch_id}/order` | usuário | — | OrderIn | — | `reorder` |
| GET | `/youtube/batches/{batch_id}/quote` | usuário | — | — | — | `quote` |
| POST | `/youtube/batches/{batch_id}/start` | usuário | — | StartIn | — | `start` |
| POST | `/youtube/batches/{batch_id}/pause` | usuário | — | — | — | `pause` |
| POST | `/youtube/batches/{batch_id}/cancel` | usuário | — | — | — | `cancel` |
| POST | `/youtube/batches/{batch_id}/retry` | usuário | — | RetryIn | — | `retry` |
