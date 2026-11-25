export type PostType = 'long_video' | 'short_video' | 'image_carousel' | 'pdf_doc';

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

export interface DocumentConstraint {
  allowed_mime_types: string[];
  max_file_size_mb: number;
  max_pages: number;
}

export interface PlatformPlacementSpec {
  platform: string;
  placement: string;
  label: string;
  supported_post_types: PostType[];
  max_title_length?: number | null;
  max_caption_length: number;
  max_hashtags: number;
  max_media_items: number;
  supports_carousel: boolean;
  image?: MediaConstraint | null;
  video?: MediaConstraint | null;
  document?: DocumentConstraint | null;
}

export type PlatformSpecsMap = Record<string, PlatformPlacementSpec>;
