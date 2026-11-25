export interface MediaConstraint {
  allowed_mime_types: string[];
  max_file_size_mb: number;
  min_width: number;
  min_height: number;
  max_width: number;
  max_height: number;
  recommended_aspect_ratios: string[];
  min_duration_sec?: number | null;
  max_duration_sec?: number | null;
  max_fps?: number | null;
  auto_convert_to_jpeg?: boolean;
}

export interface PlatformPlacementSpec {
  platform: string;
  placement: string;
  label: string;
  max_caption_length: number;
  max_hashtags: number;
  max_media_items: number;
  supports_carousel: boolean;
  image?: MediaConstraint | null;
  video?: MediaConstraint | null;
}

export type PlatformSpecsMap = Record<string, PlatformPlacementSpec>;
