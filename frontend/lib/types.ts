export type UUID = string;
export type Role = "user" | "admin";
export type Aspect = "9:16" | "1:1" | "16:9";
export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";
export type RefundStatus = "none" | "pending" | "refunded" | "denied";
export type PaymentStatus = "pending" | "approved" | "rejected" | "refunded";
export type ProjectType = "clips" | "stories" | "youtube";

export interface Profile {
  name: string;
  avatar_url: string | null;
  locale: string;
  username: string | null;
  bio: string | null;
  is_public: boolean;
}

export interface User {
  id: UUID;
  email: string;
  role: Role | string;
  is_blocked: boolean;
  created_at: string;
  profile: Profile;
}

export interface Me extends User {
  balance: number;
  reserved: number;
  unread_notifications: number;
  /** Créditos de boas-vindas aguardando confirmação do e-mail (0 = nada pendente). */
  welcome_pending: number;
  /** Conta nova que ainda não concluiu o onboarding (/boas-vindas). */
  onboarding_pending: boolean;
}

export interface AuthOut {
  user: Me;
}

export interface RegisterIn {
  email: string;
  password: string;
  name: string;
  accept_terms: boolean;
}
export interface LoginIn {
  email: string;
  password: string;
}
export interface ProfileUpdateIn {
  name?: string | null;
  avatar_url?: string | null;
  locale?: string | null;
  username?: string | null;
  bio?: string | null;
  is_public?: boolean | null;
}

export interface CreditGrant {
  at: string;
  credits: number;
}

export interface Wallet {
  balance: number;
  reserved: number;
  breakdown?: {
    subscription: number;
    addon: number;
    welcome: number;
    other: number;
    next_expiration: CreditGrant | null;
  } | null;
  next_grant?: CreditGrant | null;
  usage?: CreditUsage | null;
}

/** Consumo do ciclo atual do plano (null para quem não tem assinatura com créditos mensais). */
export type CreditAlertLevel = 20 | 10 | 0;
export interface CreditUsage {
  reference: number;
  available: number;
  reserved: number;
  consumed: number;
  consumed_percent: number;
  remaining_percent: number;
  level: CreditAlertLevel | null;
  alerts_sent: CreditAlertLevel[];
  cycle_started_at: string | null;
  next_renewal: string | null;
}

export interface Transaction {
  id: UUID;
  type: string;
  amount: number;
  balance_after: number;
  description: string;
  job_id: UUID | null;
  payment_id: UUID | null;
  is_test: boolean;
  created_at: string;
  tool: "clipes" | "video_3d" | "youtube" | null;
}

export interface Plan {
  id: string;
  name: string;
  monthly_credits: number;
  price_cents: number;
  price_label: string;
  price_per_credit_cents: number;
  features: string[];
  pending?: string[];
  recommended?: boolean;
  active?: boolean;
  annual_price_cents?: number | null;
  annual_price_label?: string | null;
  annual_monthly_equivalent_cents?: number | null;
  annual_monthly_equivalent_label?: string | null;
  annual_savings_cents?: number | null;
  annual_discount_percent?: number | null;
  /** Ferramentas liberadas pelo plano (legacy = plano antigo com acesso total). */
  tools?: ToolKey[];
  legacy?: boolean;
}

export type ToolKey = "clips" | "youtube_basic" | "youtube_pro" | "batch" | "stories" | "characters" | "factory";

/** Acesso calculado pelo backend (que verifica de novo em cada operação). */
export interface Access {
  enforced: boolean;
  state: "free" | "ok" | "grace" | "blocked";
  plan_id: string | null;
  tools: ToolKey[];
  plan_tools: ToolKey[];
  can_generate: boolean;
  paid_through: string | null;
  grace_until: string | null;
  labels: Record<ToolKey, string>;
}

export interface UpgradeQuote {
  plan_id: string;
  plan_name: string;
  billing_cycle: BillingCycle;
  amount_cents: number;
  price_label: string;
  prorated_cents: number;
  minimum_applied: boolean;
  days_left: number;
  days_total: number;
  credits_now: number;
  monthly_credit_diff: number;
  schedule: string[];
  next_amount_cents: number;
  next_price_label: string;
  to_monthly_credits: number;
  period_end: string;
}

export interface FreePlan {
  id: string;
  name: string;
  price_cents: number;
  price_label: string;
  welcome_credits: number;
  features: string[];
  pending: string[];
  tools?: ToolKey[];
}

export type BillingCycle = "monthly" | "annual";

export interface Subscription {
  id: UUID;
  plan_id: string;
  plan_name: string;
  status: "pending" | "active" | "past_due" | "canceled";
  provider: string;
  monthly_credits: number;
  amount_cents: number;
  price_label: string;
  checkout_url: string | null;
  current_period_end: string | null;
  cancel_at_period_end: boolean;
  canceled_at: string | null;
  started_at: string | null;
  is_test: boolean;
  billing_cycle?: BillingCycle;
  /** Troca agendada: vale a partir da próxima cobrança (effective_at). */
  pending_plan?: {
    id: string; name: string; effective_at?: string | null;
    monthly_credits?: number; amount_cents?: number; price_label?: string;
  } | null;
  /** Próxima cobrança prevista (valor já considera a troca agendada). */
  next_charge?: { at: string | null; amount_cents: number; price_label: string; plan_id: string } | null;
  next_grant?: CreditGrant | null;
  after_end_policy?: string;
  /** Upgrade aguardando o pagamento da diferença proporcional (nada muda antes da confirmação). */
  pending_upgrade?: {
    plan_id: string; plan_name: string; amount_cents: number; price_label: string; payment_id: string;
    checkout_url: string | null; pix_qr_code: string | null; pix_qr_code_base64: string | null;
    bank_slip_url: string | null; credits_now: number;
  } | null;
}

export interface Package {
  id: string;
  name: string;
  credits: number;
  price_cents: number;
  price_label: string;
  price_per_credit_cents: number;
  active?: boolean;
}

export interface Pricing {
  base_pack: { credits?: number; price_cents?: number; price_label?: string };
  story: Record<string, number>;
  animation_per_second?: number;
  edits: Record<string, number>;
  clips: Record<string, number>;
  youtube?: Record<string, number>;
  subtitles?: Record<string, number>;
  free_script_generations_per_project: number;
}

export interface Quote {
  credits: number;
  breakdown: Record<string, unknown>[];
  balance: number;
  sufficient: boolean;
}

export interface Page<T> {
  items: T[];
  total: number;
}

export interface Payment {
  id: UUID;
  provider: string;
  method: "pix" | "card" | string;
  package_id: string;
  credits: number;
  amount_cents: number;
  currency: string;
  status: PaymentStatus | string;
  provider_status: string | null;
  checkout_url: string | null;
  pix_qr_code: string | null;
  pix_qr_code_base64: string | null;
  bank_slip_url?: string | null;
  is_test: boolean;
  created_at: string;
  approved_at: string | null;
}

export type PayMethod = "pix" | "card" | "boleto";

export interface BillingProfile {
  provider: string;
  document_required: boolean;
  document_last4: string | null;
  methods: PayMethod[];
  test_mode: boolean;
}

export interface Asset {
  id: UUID;
  kind: string;
  content_type: string;
  size_bytes: number;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
  is_mock: boolean;
  scene_id: UUID | null;
  meta: Record<string, unknown>;
  created_at: string;
}

export type ImportPlatform = "youtube" | "twitch";

export interface ImportCheck {
  platform: ImportPlatform;
  video_id: string;
  url: string;
  title: string | null;
  author: string | null;
  thumbnail_url: string | null;
  duration_seconds: number | null;
  verified: boolean;
  available: boolean;
}

export interface Scene {
  id: UUID;
  kind: "story_scene" | "clip" | string;
  index: number;
  title: string | null;
  narration: string | null;
  visual_prompt: string | null;
  caption: string | null;
  start_seconds: number | null;
  end_seconds: number | null;
  duration_seconds: number | null;
  score: number | null;
  reframe_x: number;
  character_ids: UUID[];
  image_asset_id: UUID | null;
  audio_asset_id: UUID | null;
  output_asset_id: UUID | null;
  status: string;
  dirty: string[];
}

export interface Job {
  id: UUID;
  project_id: UUID | null;
  type: string;
  status: JobStatus | string;
  stage: string;
  progress: number;
  cost_credits: number;
  error_code: string | null;
  error_message: string | null;
  failure_kind: string | null;
  refund_status: RefundStatus | string;
  is_mock: boolean;
  output_asset_id: UUID | null;
  result: Record<string, unknown>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface StoryScene {
  index: number;
  title: string;
  narration: string;
  visual_prompt: string;
  duration_seconds: number;
  character_names: string[];
  animate?: boolean;
}

export interface StoryScript {
  title: string;
  logline: string;
  scenes: StoryScene[];
}

export interface Project {
  id: UUID;
  type: ProjectType | string;
  title: string;
  status: string;
  settings: Record<string, unknown>;
  script: StoryScript | null;
  script_generations: number;
  created_at: string;
  updated_at: string;
  // Enriquecimento da listagem (Biblioteca / Meus Projetos)
  thumbnail_url?: string | null;
  duration_seconds?: number | null;
  channel?: string | null;
  credits_used?: number;
  files?: number;
  youtube_status?: string | null;
  community_published?: boolean;
}

export interface LibraryAsset {
  id: UUID;
  kind: string;
  content_type: string;
  duration_seconds: number | null;
  size_bytes: number;
  is_mock: boolean;
  created_at: string;
  url: string;
  scene_index: number | null;
  project: { id: UUID; title: string; type: string };
}

export interface ProjectDetail extends Project {
  scenes: Scene[];
  assets: Asset[];
  jobs: Job[];
}

export interface ClipsProcessIn {
  clip_count: number;
  aspect: Aspect;
  captions: boolean;
  caption_style: "bold" | "minimal" | "karaoke";
  min_seconds: number;
  max_seconds: number;
  language: string;
}

export interface ClipUpdateIn {
  title?: string | null;
  caption?: string | null;
  start_seconds?: number | null;
  end_seconds?: number | null;
  reframe_x?: number | null;
}

export interface EditQuote {
  credits: number;
  reprocess: string[];
  reason: string;
}

export interface StoryScriptIn {
  prompt: string;
  duration_seconds: 30 | 60 | 120 | 300;
  style: string;
  aspect: Aspect;
  language: string;
  voice?: string | null;
  character_ids: UUID[];
}

export type StoryEditType = "text" | "caption" | "music" | "scene_image" | "full";

export interface StoryEditIn {
  edit_type: StoryEditType;
  scene_id?: UUID | null;
  payload: Record<string, unknown>;
  dry_run: boolean;
}

export interface CharacterIn {
  name: string;
  description: string;
  visual_traits: string;
  voice?: string | null;
}

export interface Character extends CharacterIn {
  id: UUID;
  voice: string | null;
  created_at: string;
  reference_url: string | null;
}

export type NotificationCategory = "social" | "chat" | "projects" | "billing" | "admin";

export interface Notification {
  id: UUID;
  kind: string;
  category: NotificationCategory;
  title: string;
  body: string;
  link: string | null;
  read_at: string | null;
  created_at: string;
}

export interface NotificationPage extends Page<Notification> {
  unread: number;
}

export interface NotificationPrefs {
  categories: { key: NotificationCategory; label: string; description: string; locked: boolean; enabled: boolean }[];
}

export interface FileUrl {
  url: string;
  expires_in: number;
  is_mock: boolean;
}

export interface ProviderStatus {
  provider: string;
  mode: string;
  configured: boolean;
  label: string;
}

export interface SystemConfig {
  brand_name: string;
  ai_provider_mode: string;
  payment_provider: string;
  providers: Record<string, ProviderStatus>;
}

export interface AdminUser extends User {
  balance?: number;
  reserved?: number;
}

export interface AdminUserDetail {
  user?: AdminUser;
  wallet?: Wallet;
  transactions?: Transaction[];
  payments?: Payment[];
  jobs?: Job[];
  [key: string]: unknown;
}

export interface AdminJob extends Job {
  user_id?: UUID;
  logs?: unknown;
  [key: string]: unknown;
}

export interface AdminProvider {
  kind: string;
  provider?: string;
  mode?: string;
  enabled?: boolean;
  configured?: boolean;
  label?: string;
  cost_per_unit_cents?: number;
  options?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface Audit {
  id: UUID;
  actor_id: UUID | null;
  action: string;
  target_type: string;
  target_id: string | null;
  reason: string | null;
  data: Record<string, unknown>;
  ip: string | null;
  created_at: string;
}

export interface UserStats {
  youtube_projects: number;
  youtube_videos_completed: number;
  youtube_published: number;
  youtube_scheduled: number;
  youtube_channels: number;
  clips_projects: number;
  stories_projects: number;
  videos_processed: number;
  clips_generated: number;
  stories_completed: number;
  minutes_processed: number;
  credits_consumed_30d: number;
  followers: number;
  views_received: number;
  likes_received: number;
}

// ---------- Comunidade ----------
export type FeedFilter = "for_you" | "recent" | "popular" | "liked" | "viewed" | "3d" | "clips" | "youtube" | "following";
export type PostVisibility = "public" | "unlisted" | "private";
export interface Author {
  id: UUID;
  name: string;
  username: string | null;
  avatar_url: string | null;
}
export interface Category {
  slug: string;
  name: string;
}
export interface Post {
  id: UUID;
  project_id: UUID | null;
  asset_id: UUID | null;
  title: string;
  description: string;
  kind: ProjectType;
  visibility: PostVisibility;
  status: "active" | "removed";
  category: Category | null;
  author: Author;
  created_at: string;
  view_count: number;
  like_count: number;
  comment_count: number;
  share_count: number;
  liked_by_me: boolean;
  is_owner: boolean;
  video_url: string | null;
  thumbnail_url: string | null;
  duration_seconds: number | null;
  is_mock: boolean;
}
export interface FeedPage {
  items: Post[];
  next_offset: number | null;
  private?: boolean;
}
export interface Comment {
  id: UUID;
  post_id: UUID;
  parent_id: UUID | null;
  body: string;
  author: Author;
  created_at: string;
  like_count: number;
  reply_count: number;
  liked_by_me: boolean;
  is_owner: boolean;
  deleted: boolean;
}
export interface PublicProfile {
  id: UUID;
  name: string;
  username: string;
  avatar_url: string | null;
  bio: string | null;
  joined_at: string;
  is_public: boolean;
  is_me: boolean;
  is_following: boolean;
  followers: number;
  following: number;
  views_received: number;
  likes_received: number;
  posts: number;
}
export interface PublishIn {
  project_id: UUID;
  asset_id: UUID;
  title: string;
  description: string;
  category: string | null;
  thumbnail_asset_id?: UUID | null;
  visibility: PostVisibility;
}
export type ReportReason = "spam" | "ofensivo" | "violencia" | "sexual" | "direitos_autorais" | "enganoso" | "outro";

// ---------- Bate-papo ----------
export interface ChatRoom {
  id: UUID;
  slug: string;
  name: string;
  description: string;
  icon: string;
  access: "public" | "readonly";
  is_archived: boolean;
  member_count: number;
  online_count: number;
  unread_count: number;
  last_message_at: string | null;
  is_member: boolean;
  can_post: boolean;
}
export interface ChatAuthor {
  id: UUID;
  name: string;
  username: string | null;
  avatar_url: string | null;
}
export interface ChatAttachment {
  id: UUID;
  kind: "image" | "video";
  content_type: string;
  size_bytes: number;
  width: number | null;
  height: number | null;
  url?: string;
}
export interface ChatMessage {
  id: UUID;
  room_id: UUID;
  author: ChatAuthor;
  body: string;
  created_at: string;
  edited_at: string | null;
  deleted: boolean;
  removed_by_moderation: boolean;
  reply_to: { id: UUID; author: string; author_id: UUID; body: string; deleted: boolean } | null;
  reactions: { emoji: string; count: number; user_ids: string[] }[];
  attachments: ChatAttachment[];
  link_preview: { url: string; title: string; description: string | null; image: string | null; site: string | null } | null;
}
export interface ChatPage {
  items: ChatMessage[];
  has_more: boolean;
}
export interface ChatConfig {
  emojis: string[];
  icons: string[];
  max_chars: number;
  max_attachments: number;
  max_image_mb: number;
  max_video_mb: number;
  presence_ttl_seconds: number;
}
export type ChatEvent =
  | { type: "ready"; user_id: string }
  | { type: "subscribed"; room_id: string }
  | { type: "pong"; t?: number }
  | { type: "error"; detail: string; room_id?: string }
  | { type: "message.created" | "message.updated" | "message.deleted" | "reaction.updated"; room_id: string; message: ChatMessage }
  | { type: "presence"; room_id: string; online_count: number; online_ids: string[] }
  | { type: "typing"; room_id: string; user: { id: string; name: string } }
  | { type: "room.activity"; room_id_ref: string; author_id: string }
  | { type: "room.updated" };

// ---------- Estúdio YouTube ----------
export interface YoutubeOverview {
  stats: {
    channels_connected: number;
    channels_attention: number;
    videos_produced: number;
    videos_published: number;
    awaiting_publication: number;
    productions_in_progress: number;
    productions_failed: number;
    /** null quando nenhum canal foi sincronizado com a API oficial (nunca estimado). */
    total_views: number | null;
    total_subscribers: number | null;
    credits_used: number;
  };
  recent_productions: { id: string; title: string; status: string; updated_at: string | null }[];
  recent_publications: YoutubePublicationBrief[];
  upcoming_schedules: YoutubePublicationBrief[];
  saved_ideas: { id: string; title: string; niche: string; is_favorite: boolean; created_at: string | null }[];
  tasks_in_progress: { id: string; type: string; status: string; progress: number; stage: string; created_at: string | null }[];
  notifications: { id: string; title: string; body: string; link: string | null; created_at: string | null }[];
}

export interface YoutubePublicationBrief {
  id: string;
  title: string;
  status: string;
  visibility: "private" | "unlisted" | "public";
  scheduled_at: string | null;
  published_at: string | null;
  youtube_video_id: string | null;
}

export interface YoutubeChannel {
  id: string;
  youtube_channel_id: string;
  title: string;
  description: string;
  custom_url: string | null;
  thumbnail_url: string | null;
  subscriber_count: number | null;
  hidden_subscriber_count: boolean;
  view_count: number | null;
  video_count: number | null;
  status: "active" | "token_expired" | "revoked" | "error" | "disconnected";
  is_default: boolean;
  last_synced_at: string | null;
  last_error: string | null;
  connected_at: string | null;
}

export interface YoutubeChannelList {
  available: boolean;
  reason: "not_configured" | "missing_dependency" | null;
  message: string | null;
  max_channels: number;
  scopes: string[];
  items: YoutubeChannel[];
}

export interface OpportunityFactor { key: string; label: string; points: number; max: number }
export interface Opportunity {
  score: number | null;
  label: string;
  factors: OpportunityFactor[];
  reasons: string[];
  missing: string[];
}

export interface IdeaSearchResult {
  video_id: string;
  title: string;
  description: string;
  tags: string[];
  channel_id: string | null;
  channel_title: string;
  channel_url: string | null;
  channel_thumbnail_url: string | null;
  channel_subscribers: number | null;
  channel_avg_views: number | null;
  published_at: string | null;
  thumbnail_url: string | null;
  duration_seconds: number | null;
  views: number | null;
  likes: number | null;
  comments: number | null;
  relative_performance: number | null;
  url: string;
  opportunity: Opportunity;
}

export interface IdeaSearchFilters {
  query?: string;
  niche?: string;
  subniche?: string;
  keyword?: string;
  country?: string;
  language?: string;
  period?: "7d" | "30d" | "90d" | "365d" | "any";
  duration?: "any" | "short" | "medium" | "long";
  min_views?: number;
  max_views?: number;
  min_subscribers?: number;
  max_subscribers?: number;
  sort?: "relevance" | "views" | "date" | "relative" | "small_first";
  preset?: "high_performance" | "small_channels" | "large_channels" | "short" | "long";
  page_token?: string;
}

export interface IdeaSearchResponse {
  items: IdeaSearchResult[];
  next_page_token: string | null;
  cached: boolean;
  query: string;
}

export interface IdeaAnalysis {
  central_subject: string;
  proposal: string;
  target_audience: string;
  title_hook: string;
  narrative_structure: string;
  performance_reasons: string[];
  format: string;
  original_approach: string;
  related_topics: string[];
  new_ideas: { title: string; angle: string }[];
}

export interface YoutubeIdea {
  id: string;
  title: string;
  topic: string;
  niche: string;
  notes: string;
  status: "saved" | "in_production" | "produced" | "archived";
  is_favorite: boolean;
  channel_id: string | null;
  reference: Partial<IdeaSearchResult> & { analysis?: IdeaAnalysis; analyzed_at?: string; analysis_is_mock?: boolean; saved_at?: string };
  created_at: string | null;
  updated_at: string | null;
}

export interface IdeasConfig {
  available: boolean;
  message: string | null;
  niches: string[];
  analysis_cost: number;
}

export interface ScriptStep { key: string; enabled: boolean; instructions: string }
export interface YoutubeTemplate {
  id: string;
  name: string;
  settings: Record<string, unknown>;
  script_structure: ScriptStep[];
  identity: Record<string, unknown> & { logo_url: string | null; watermark_url: string | null };
  is_default: boolean;
  channel_ids: string[];
  default_for_channel_ids: string[];
  created_at: string | null;
  updated_at: string | null;
}
export interface TemplatesCatalog {
  editing_styles: { key: string; label: string }[];
  script_steps: { key: string; label: string }[];
  defaults: { settings: Record<string, unknown>; script_structure: ScriptStep[]; identity: Record<string, unknown> };
  max_templates: number;
}

export interface StyleConfig {
  palette: string[];
  typography: { heading: string; body: string };
  captions: { enabled: boolean; style: string; position: string; size: string; color: string; highlight_color: string; uppercase: boolean };
  animations: string[];
  transition: string;
  transitions: string[];
  composition: string;
  graphic_elements: string[];
  textures: string[];
  effects: string[];
  camera_movements: string[];
  pace: { cuts_per_minute: number; label: string };
  music: { enabled: boolean; mood: string; volume: number };
  visual_style: string;
}
export interface EditingStyle {
  key: string;
  label: string;
  description: string;
  characteristics: string[];
  config: StyleConfig | null;
  builtin: boolean;
  id?: string;
  status?: "pending" | "analyzing" | "ready" | "failed";
  is_mock?: boolean;
  reference?: { kind: "images" | "video"; frames: string[]; extracted_palette: string[] };
}
export interface StylesResponse { builtin: EditingStyle[]; custom: EditingStyle[]; analysis_cost: number; max_custom: number }

export interface ProductionScene {
  id: string;
  index: number;
  title: string | null;
  narration: string | null;
  caption: string | null;
  visual_prompt: string | null;
  duration_seconds: number | null;
  status: string;
  dirty: string[];
  media_type: string;
  transition: string;
  effects: string[];
  has_audio: boolean;
  image_url: string | null;
  video_url: string | null;
}
export interface ProductionThumb { id: string; url: string | null; source: string; design: Record<string, unknown> | null; is_mock: boolean; selected: boolean }
export interface ProductionMetadata {
  titles: string[];
  selected_title: string;
  description: string;
  description_intro?: string;
  tags: string[];
  hashtags: string[];
  links: string[];
  is_mock?: boolean;
}
export interface SeoScore {
  score: number;
  factors: { key: string; label: string; points: number; max: number }[];
  recommendations: string[];
  disclaimer: string;
}
export interface VoiceCatalog {
  provider: string;
  language: string;
  supported: boolean;
  voices: { id: string; name: string; gender: "F" | "M" | string }[];
}

export interface ProductionSummary {
  id: string;
  title: string;
  status: string;
  mode: "automatic" | "assisted" | "custom";
  theme: string;
  channel_id: string | null;
  duration_seconds: number;
  aspect: string;
  thumbnail_url: string | null;
  created_at: string | null;
  updated_at: string | null;
}
export interface Production extends ProductionSummary {
  settings: { template_id: string | null; idea_id: string | null; language: string; approvals: Record<string, boolean>;
    export: { aspect: string; height: number; fps: number; quality: string } };
  brief: Record<string, unknown> & { voice?: string; speech_rate?: number; language?: string; editing_style_label?: string | null;
    palette?: string[]; tone?: string; visual_style?: string };
  script: { title: string; summary: string; sections: { key: string; text: string }[];
    quality?: { checks: { key: string; ok: boolean; note: string }[]; factual_claims: string[] } } | null;
  scenes: ProductionScene[];
  render: { id: string; kind: "render" | "manifest"; url: string | null; is_mock: boolean; duration_seconds: number | null } | null;
  needs_render: boolean;
  music: { asset_id: string; volume: number; fade_in: number; fade_out: number; filename?: string; url: string | null } | null;
  thumbnails: ProductionThumb[];
  metadata: ProductionMetadata | null;
  seo: SeoScore | null;
  chapters: { time: string; title: string }[];
  running_job: { id: string; type: string; progress: number; stage: string } | null;
  integrations: { clips_project_id: string | null; community_post_id: string | null; publishable: boolean };
  last_failure: { job_id: string; type: string; message: string; code: string | null; refund_status: string; at: string } | null;
}

export type PublicationStatus = "draft" | "in_review" | "awaiting_approval" | "approved" | "scheduled" | "preparing" | "uploading"
  | "published" | "failed" | "cancelled";

export interface PublicationIssue { code: string; message: string; field: string | null }

export interface Publication {
  id: string;
  status: PublicationStatus;
  progress: number;
  project: { id: string; title: string } | null;
  channel: { id: string; title: string; thumbnail_url: string | null; status: string; can_upload: boolean } | null;
  video: { id: string; kind: string; is_mock: boolean; url: string | null; duration_seconds: number | null; size_bytes: number } | null;
  thumbnail_asset_id: string | null;
  thumbnail_url: string | null;
  thumbnails: { id: string; url: string | null }[];
  title: string;
  description: string;
  tags: string[];
  visibility: "private" | "unlisted" | "public";
  scheduled_at: string | null;
  options: { category_id: string; default_language: string | null; made_for_kids: boolean | null; contains_synthetic_media: boolean; notify_subscribers: boolean };
  review: { issues?: PublicationIssue[]; checked_at?: string };
  fingerprint: string | null;
  confirmed_at: string | null;
  can_retry: boolean;
  resumable: boolean;
  bytes_uploaded: number;
  attempts: number;
  youtube_video_id: string | null;
  youtube_url: string | null;
  thumbnail_status: string | null;
  published_at: string | null;
  error_message: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface PublicationList {
  items: Publication[];
  quota: { used: number; limit: number; upload_cost: number; uploads_left: number; resets_at: string };
  google: { available: boolean; reason: string | null; message: string | null };
  categories: Record<string, string>;
}

export interface PublicationAttempt { id: string; action: string; outcome: string; http_status: number | null; message: string; created_at: string }

export interface AnalyticsTotals {
  views: number; minutes_watched: number; average_view_duration: number | null;
  subscribers_gained: number; subscribers_lost: number; subscribers_net: number; estimated_revenue: number | null;
}
export interface AnalyticsVideo {
  youtube_video_id: string; title: string; thumbnail_url: string | null; published_at: string | null; views: number | null;
  minutes_watched: number | null; average_view_duration: number | null; average_view_percentage: number | null;
  likes: number | null; comments: number | null; subscribers_gained: number | null; url: string;
}
export interface AnalyticsChannel {
  id: string; title: string; thumbnail_url: string | null; status: string; subscriber_count: number | null; hidden_subscriber_count: boolean;
  video_count: number | null; view_count: number | null; public_synced_at: string | null; analytics_authorized: boolean;
  revenue_authorized: boolean; revenue_available: boolean; analytics_status: string | null; analytics_error: string | null;
  analytics_synced_at: string | null;
}
export interface AnalyticsReport {
  period: string; start: string; end: string; lag_note: string;
  google: { available: boolean; message: string | null };
  sources: Record<string, string>;
  channels: { id: string; title: string; thumbnail_url: string | null; status: string; analytics_status: string | null; analytics_synced_at: string | null }[];
  channel: AnalyticsChannel | null;
  state: "no_channel" | "not_authorized" | "waiting_sync" | "ok";
  unavailable?: { metric: string; reason: string }[];
  summary?: AnalyticsTotals | null;
  previous?: AnalyticsTotals | null;
  series?: { day: string; views: number | null; minutes_watched: number | null; subscribers_gained: number | null; subscribers_lost: number | null; estimated_revenue: number | null }[];
  bucket_mode?: "week" | "month";
  buckets?: { key: string; views: number; minutes_watched: number; subscribers_net: number }[];
  videos?: AnalyticsVideo[];
  videos_note?: string | null;
  publications?: { months: { month: string; total: number; clipia: number }[]; catalog_size: number; clipia_total: number; catalog_available: boolean };
}
export interface AnalyticsVideoDetail {
  video: AnalyticsVideo; start: string; end: string; source: string; fetched_at: string;
  series: { day: string; views: number | null; minutes_watched: number | null; average_view_duration: number | null }[];
  retention: { position: number | null; watch_ratio: number | null; relative: number | null }[] | null;
  retention_note: string | null;
}

export type BatchStatus = "draft" | "running" | "paused" | "completed" | "cancelled";
export type BatchItemStatus = "pending" | "running" | "completed" | "failed" | "cancelled" | "insufficient_balance";
export interface BatchConfig {
  template_id: string | null; style_key: string | null; duration_seconds: number; language: string; voice: string;
  speech_rate: number; aspect: string | null; tone: string | null; extra: string;
}
export interface BatchItem {
  id: string; position: number; theme: string; idea_id: string | null; status: BatchItemStatus; progress: number; stage: string | null;
  attempts: number; error_message: string | null;
  project: { id: string; title: string; status: string; thumbnail_url: string | null } | null;
}
export interface BatchQuote {
  per_video: number; breakdown: { item: string; credits: number }[]; pending: number; total: number; balance: number;
  sufficient: boolean; affordable: number;
}
export interface Batch {
  id: string; name: string; status: BatchStatus; strategy: "all" | "partial"; config: BatchConfig; channel_id: string | null;
  labels: { template: string | null; style: string | null; channel: string | null };
  counts: Record<BatchItemStatus, number>; total: number; overall_progress: number;
  started_at: string | null; finished_at: string | null; created_at: string | null;
  items?: BatchItem[]; quote?: BatchQuote;
}
