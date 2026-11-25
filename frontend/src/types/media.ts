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

export interface ResearchSource {
  title: string;
  url: string;
  snippet: string;
  provider: string;
}

export interface ResearchContext {
  fresh_facts: string[];
  winning_angles_and_hooks: string[];
  trending_keywords: string[];
  platform_best_practices: string[];
  competitor_takeaways: string[];
  sources: ResearchSource[];
}

export interface WebResearchTelemetry {
  search_provider_used: 'wigolo' | 'tavily' | 'off' | 'none' | string;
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

export interface WebResearchResponse {
  post_id: string;
  research_context: ResearchContext;
  planned_queries: string[];
  telemetry: WebResearchTelemetry;
}

export interface SEOTargetResult {
  spec_key: string;
  label: string;
  seo_score: number;
  passed: boolean;
  revision_count: number;
  deterministic_violations: string[];
  critic_strengths: string[];
  critic_feedback: string[];
  generated_metadata: Record<string, unknown>;
  editor_fields: {
    title: string;
    caption: string;
    hashtags: string;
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
