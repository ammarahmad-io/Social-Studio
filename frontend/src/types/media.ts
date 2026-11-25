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
