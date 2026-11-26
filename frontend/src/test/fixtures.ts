import { createInitialPipelineSteps, useStudioStore } from '../store/useStudioStore';
import type { MediaAssetItem } from '../types/media';
import type { PlatformPlacementSpec, PlatformSpecsMap } from '../types/specs';

export function makeSpec(overrides: Partial<PlatformPlacementSpec>): PlatformPlacementSpec {
  return {
    platform: 'youtube',
    placement: 'shorts',
    label: 'YouTube Shorts',
    supported_post_types: ['short_video'],
    max_title_length: 100,
    max_caption_length: 5000,
    max_hashtags: 15,
    max_media_items: 1,
    supports_carousel: false,
    image: null,
    video: {
      allowed_mime_types: ['video/mp4'],
      max_file_size_mb: 256,
      min_width: 0,
      min_height: 0,
      max_width: 4000,
      max_height: 4000,
      recommended_aspect_ratios: ['9:16'],
      max_duration_sec: 180,
    },
    document: null,
    ...overrides,
  };
}

export const SPECS: PlatformSpecsMap = {
  youtube_shorts: makeSpec({}),
  youtube_long: makeSpec({
    placement: 'long',
    label: 'YouTube Video (Long-form)',
    supported_post_types: ['long_video'],
  }),
  instagram_reels: makeSpec({
    platform: 'instagram',
    placement: 'reels',
    label: 'Instagram Reels',
    max_caption_length: 2200,
    max_hashtags: 30,
  }),
};

export function makeAsset(overrides: Partial<MediaAssetItem> = {}): MediaAssetItem {
  return {
    asset_id: 'asset-1',
    object_key: 'uploads/asset-1.mp4',
    original_filename: 'earbuds_review.mp4',
    mime_type: 'video/mp4',
    file_size_bytes: 128 * 1024 * 1024,
    storage_provider: 'local',
    upload_status: 'confirmed',
    sort_order: 0,
    post_id: null,
    width: 1080,
    height: 1920,
    duration_sec: 45,
    fps: 30,
    preflight_report: { placements: {}, all_passed: true },
    fallback_used: false,
    fallback_reason: null,
    ...overrides,
  };
}

const initialState = useStudioStore.getState();

/** Reset the global Zustand store between tests, applying optional overrides. */
export function resetStore(overrides: Partial<ReturnType<typeof useStudioStore.getState>> = {}) {
  useStudioStore.setState(
    {
      ...initialState,
      specs: SPECS,
      pipelineSteps: createInitialPipelineSteps(),
      ...overrides,
    },
    true,
  );
}
