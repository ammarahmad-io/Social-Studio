export type StorageProvider = 'r2' | 'local';

export interface StorageSettings {
  preferred_provider: StorageProvider;
  auto_fallback_to_local: boolean;
  r2_account_id: string | null;
  r2_bucket_name: string | null;
  r2_public_base_url: string | null;
  has_r2_credentials: boolean;
}

export interface StorageSettingsUpdate {
  preferred_provider: StorageProvider;
  auto_fallback_to_local: boolean;
  r2_account_id?: string;
  r2_bucket_name?: string;
  r2_public_base_url?: string;
  r2_access_key?: string;
  r2_secret_key?: string;
}

export interface TestR2Payload {
  r2_account_id?: string;
  r2_bucket_name?: string;
  r2_access_key?: string;
  r2_secret_key?: string;
}

export interface TestR2Result {
  ok: boolean;
  message: string;
}

export interface PlacementResult {
  label?: string;
  passed: boolean;
  issues: string[];
}

export interface PreflightReport {
  metadata?: Record<string, unknown>;
  placements?: Record<string, PlacementResult>;
  converted?: {
    object_key: string;
    mime_type: string;
    file_size_bytes: number;
    original_object_key: string;
    original_mime_type: string;
    original_dimensions?: string | null;
    new_dimensions?: string | null;
    reasons?: string[];
  } | null;
  all_passed?: boolean;
  error?: string;
}

export interface MediaAssetItem {
  asset_id: string;
  object_key: string;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  storage_provider: StorageProvider;
  upload_status: 'pending' | 'confirmed' | 'failed';
  sort_order: number;
  post_id: string | null;
  width: number | null;
  height: number | null;
  duration_sec: number | null;
  fps: number | null;
  preflight_report: PreflightReport | null;
  fallback_used: boolean;
  fallback_reason: string | null;
}

export interface ChapterBeat {
  timestamp: string;
  start_sec: number;
  title: string;
  summary: string;
}

export interface ContentBrief {
  core_thesis: string;
  niche_category: string;
  target_audience: string;
  tone: string;
  detected_hooks: string[];
  key_points: string[];
  chapters: ChapterBeat[];
  transcript_text: string;
  candidate_keywords: string[];
  duration_sec?: number | null;
  aspect_ratio?: string | null;
  ocr_text?: string | null;
  visual_highlights?: string[];
  alt_texts?: string[];
}

export interface VideoIngestTelemetry {
  asr_model_used: string;
  retry_count: number;
  audio_size_bytes: number;
  chunk_count: number;
  llm_provider: 'agnes' | 'groq_fallback' | 'none' | string;
  llm_model: string;
  fallback_triggered: boolean;
  fallback_reason: string | null;
  timings_ms: {
    extract_audio_ms?: number;
    transcribe_ms?: number;
    analyze_ms?: number;
    total_ms?: number;
  };
}

export interface VideoIngestResponse {
  post_id: string;
  asset_id: string;
  verdict: 'good' | 'bad_transcript' | 'no_speech';
  verdict_reason: string;
  user_action_required: string | null;
  content_brief: ContentBrief | null;
  telemetry: VideoIngestTelemetry;
}

export interface ImageIngestTelemetry {
  image_count: number;
  batch_count: number;
  total_compressed_bytes: number;
  llm_provider: 'agnes' | 'groq_fallback' | 'none' | string;
  llm_model: string;
  fallback_triggered: boolean;
  fallback_reason: string | null;
  timings_ms: {
    prepare_images_ms?: number;
    vision_ms?: number;
    vision_batches_ms?: number;
    synthesis_ms?: number;
    total_ms?: number;
  };
}

export interface ImageIngestResponse {
  post_id: string;
  asset_ids: string[];
  verdict: 'good' | 'unreadable';
  verdict_reason: string;
  content_brief: ContentBrief | null;
  telemetry: ImageIngestTelemetry;
}

export type SearchProvider = 'wigolo' | 'tavily' | 'off';

export interface SearchSettings {
  preferred_provider: SearchProvider;
  auto_fallback: boolean;
  wigolo_base_url: string;
  has_tavily_key: boolean;
  tavily_key_hint: string | null;
}

/** GET /api/search/status: the search the next run will really use. */
export interface SearchStatus {
  active: SearchProvider | 'none';
  preferred_provider: SearchProvider;
  wigolo_online: boolean;
}

export interface SearchSettingsUpdate {
  preferred_provider: SearchProvider;
  auto_fallback: boolean;
  wigolo_base_url?: string;
  tavily_api_key?: string;
  clear_tavily_key?: boolean;
}

export interface TestSearchPayload {
  provider: 'wigolo' | 'tavily';
  wigolo_base_url?: string;
  tavily_api_key?: string;
}

export interface TestSearchResult {
  ok: boolean;
  provider: string;
  message: string;
}

export interface PlannedQueries {
  platform_seo_query: string;
  packaging_templates_query: string;
  instruction_approach_query?: string | null;
  rationale: string;
}

export interface ResearchSource {
  title: string;
  url: string;
  snippet: string;
  provider: string;
}

export interface ResearchContext {
  playbook_mode?: string;
  title_formulas: string[];
  description_structure: string[];
  hashtag_and_tag_strategy: string[];
  hook_and_cta_patterns: string[];
  things_to_avoid: string[];
  competitor_structural_takeaways: string[];
  sources: ResearchSource[];
  /** Per competitor link: did the AI actually read it? Only present when links were pasted. */
  reference_checks?: ReferenceCheck[];
  /** Saved competitor channels this run learned from (creator-specific, never cached for others). */
  competitor_channels?: RunCompetitorChannel[];
}

export interface ReferenceCheck {
  url: string;
  status: 'read' | 'failed' | 'skipped';
  title: string | null;
  reason: string | null;
}

export interface ResearchTelemetry {
  cache_hit: boolean;
  cache_expires_at?: string | null;
  niche_bucket?: string | null;
  search_provider_used: 'cache' | 'wigolo' | 'tavily' | 'off' | 'none' | string;
  original_provider?: string | null;
  fallback_triggered: boolean;
  fallback_reason: string | null;
  queries_run: number;
  sources_found: number;
  urls_fetched: number;
  llm_provider: string;
  llm_model: string;
  timings_ms: {
    plan_queries_ms?: number;
    search_ms?: number;
    synthesize_ms?: number;
    total_ms?: number;
  };
}

export type WebResearchTelemetry = ResearchTelemetry;

export interface WebResearchResponse {
  post_id: string;
  research_context: ResearchContext;
  planned_queries: string[];
  telemetry: ResearchTelemetry;
}

export interface ChapterItem {
  timestamp: string;
  title: string;
}

export interface EditableTargetDraft {
  title: string;
  caption: string;
  hashtags: string[];
  youtube_tags: string[];
  pinned_comment: string;
  thumbnail_text: string;
  chapters: ChapterItem[];
  alt_texts: string[];
}

export interface PipelineMediaAsset {
  id: string;
  filename: string;
  mime_type: string;
  width: number | null;
  height: number | null;
  duration_sec: number | null;
  sort_order: number;
  storage_provider: string;
  preview_url: string;
}

export type ScoreBreakdownKey = 'hook_and_title' | 'discoverability' | 'formatting' | 'factual_accuracy';

/** Points per rubric category from the AI critic (absent on jobs created before this existed). */
export type ScoreBreakdown = Record<ScoreBreakdownKey, { points: number; note: string }>;

export interface SEOTargetResult {
  spec_key: string;
  label: string;
  seo_score: number;
  score_breakdown?: ScoreBreakdown | null;
  /** Critic's check of the creator's notes (focus/title). null/undefined when no notes were given. */
  follows_creator_direction?: boolean | null;
  passed: boolean;
  revision_count: number;
  publish_status?: string;
  external_post_id?: string | null;
  published_url?: string | null;
  error_message?: string | null;
  published_at?: string | null;
  deterministic_violations: string[];
  critic_strengths: string[];
  critic_feedback: string[];
  generated_metadata: Record<string, unknown>;
  editor_fields: {
    title: string;
    caption: string;
    hashtags: string[] | string;
    youtube_tags?: string[];
    pinned_comment?: string;
    thumbnail_text?: string;
    chapters?: ChapterItem[];
    alt_texts?: string[];
  };
  telemetry: {
    llm_provider: string;
    llm_model: string;
    fallback_triggered: boolean;
    timings_ms: {
      strategist_ms?: number;
      critic_ms?: number;
      total_ms?: number;
    };
  };
}

export interface SEOGenerateResponse {
  post_id: string;
  targets: Record<string, SEOTargetResult>;
  total_ms: number;
}

export type PipelineStatus =
  | 'idle'
  | 'running'
  | 'awaiting_approval'
  | 'approved'
  | 'halted'
  | 'error';

export type PipelineStepKey =
  | 'ingesting'
  | 'researching'
  | 'generating_seo'
  | 'human_approval';

export type PipelineStepStatus =
  | 'pending'
  | 'running'
  | 'completed'
  | 'skipped'
  | 'halted'
  | 'awaiting'
  | 'error';

export interface PipelineStepState {
  status: PipelineStepStatus;
  message: string;
}

export interface RecentPipelinePost {
  id: string;
  thread_id: string | null;
  post_type: string;
  status: string;
  language: string;
  created_at: string | null;
  updated_at: string | null;
  target_count: number;
  preview_title: string;
}

/** A selected platform the uploaded media can't be posted to (left out of the run). */
export interface SkippedPlacement {
  spec_key: string;
  label: string;
  issues: string[];
}

export interface PipelineStartResponse {
  post_id: string;
  thread_id: string;
  status: string;
  target_placements?: string[];
  skipped_placements?: SkippedPlacement[];
}

export interface PipelineStateResponse {
  post_id: string;
  thread_id: string | null;
  post_type: string;
  language: string;
  status: string;
  user_instructions: string;
  competitor_refs: string[];
  is_interrupted: boolean;
  interrupt_payload: Record<string, unknown> | null;
  next_nodes: string[];
  regeneration_count: number;
  user_action_required: string | null;
  can_continue?: boolean;
  content_brief: ContentBrief | null;
  research_context: ResearchContext | null;
  research_telemetry?: ResearchTelemetry | null;
  targets: Record<string, SEOTargetResult>;
  selected_placements: string[];
  media_assets?: PipelineMediaAsset[];
}

export interface PipelineResumeResponse {
  post_id: string;
  thread_id: string;
  status: string;
  is_interrupted: boolean;
  regeneration_count: number;
  interrupt_payload: Record<string, unknown> | null;
  targets: Record<string, SEOTargetResult>;
}

export type PublishVisibility = 'private' | 'unlisted' | 'public';

export interface SocialAccountSummary {
  id: string;
  platform: string;
  account_name: string;
  account_handle: string;
  external_account_id: string;
  avatar_url: string | null;
  is_active: boolean;
  token_expires_at: string | null;
  created_at: string | null;
}

export interface AccountsListResponse {
  accounts: SocialAccountSummary[];
  configured_providers: {
    youtube: boolean;
  };
}

export interface PublishTargetResult {
  spec_key: string;
  platform: string;
  ok: boolean;
  publish_status: string;
  external_post_id: string | null;
  published_url: string | null;
  privacy_status?: string | null;
  published_at?: string | null;
  error_message: string | null;
  retryable?: boolean;
  error_code?: string | null;
}

export interface PublishPostResponse {
  post_id: string;
  post_status: string;
  results: PublishTargetResult[];
}

// --------------------------------------------------------------------------- //
// Saved competitor channels (YouTube)
// --------------------------------------------------------------------------- //
export interface CompetitorVideo {
  video_id: string;
  title: string;
  tags?: string[];
  views: number;
  outlier_score: number | null;
  is_short: boolean;
  duration_sec?: number;
  published_at?: string | null;
  thumbnail_url?: string | null;
}

export interface CompetitorInsights {
  summary: string;
  title_patterns: string[];
  hook_and_description_patterns: string[];
  tag_and_hashtag_patterns: string[];
  format_notes: string[];
}

export interface CompetitorChannel {
  id: string;
  platform: string;
  channel_id: string;
  handle: string | null;
  title: string;
  avatar_url: string | null;
  channel_url: string;
  subscriber_count: number | null;
  video_count: number | null;
  enabled: boolean;
  stats: { videos_sampled: number; median_views: number; shorts_share: number; uploads_per_week: number } | null;
  top_videos: CompetitorVideo[];
  insights: CompetitorInsights | null;
  analyzed_at: string | null;
  analysis_error: string | null;
  created_at: string | null;
}

export interface CompetitorsListResponse {
  competitors: CompetitorChannel[];
  has_api_key: boolean;
  max_saved: number;
  max_per_run: number;
  cache_hours: number;
}

/** What a run actually used from a saved channel (stored in research_context.competitor_channels). */
export interface RunCompetitorChannel {
  channel_id: string;
  title: string;
  handle: string | null;
  median_views: number | null;
  insights: CompetitorInsights;
  /** topic_match: false means nothing on this topic was found, so these are the channel's overall best. */
  examples: { title: string; views: number | null; outlier_score: number | null; video_id: string; topic_match?: boolean }[];
}
