import type { PlatformPlacementSpec, PostType } from '../types/specs';

export type PlatformId = 'youtube' | 'instagram' | 'tiktok' | 'linkedin' | 'facebook' | 'x' | 'other';

export const PLATFORM_NAMES: Record<PlatformId, string> = {
  youtube: 'YouTube',
  instagram: 'Instagram',
  tiktok: 'TikTok',
  linkedin: 'LinkedIn',
  facebook: 'Facebook',
  x: 'X',
  other: 'Platform',
};

const KNOWN: PlatformId[] = ['youtube', 'instagram', 'tiktok', 'linkedin', 'facebook', 'x'];

/** Resolve which social network a placement key (e.g. `instagram_reels`) belongs to. */
export function platformFromKey(specKey: string, spec?: Pick<PlatformPlacementSpec, 'platform'>): PlatformId {
  const fromSpec = (spec?.platform || '').toLowerCase();
  if (fromSpec === 'twitter') return 'x';
  if ((KNOWN as string[]).includes(fromSpec)) return fromSpec as PlatformId;
  const prefix = specKey.toLowerCase().split('_')[0];
  if (prefix === 'twitter') return 'x';
  return (KNOWN as string[]).includes(prefix) ? (prefix as PlatformId) : 'other';
}

const PLACEMENT_SHORT_LABELS: Record<string, string> = {
  youtube_long: 'Video',
  youtube_shorts: 'Shorts',
  instagram_feed: 'Feed',
  instagram_reels: 'Reels',
  tiktok_video: 'Video',
  linkedin_post: 'Post',
  facebook_post: 'Page Post',
  facebook_reels: 'Reels',
  x_post: 'Post',
};

/** Short, friendly placement name shown under the platform name (e.g. "Reels"). */
export function placementShortLabel(specKey: string, spec?: Pick<PlatformPlacementSpec, 'label'>): string {
  if (PLACEMENT_SHORT_LABELS[specKey]) return PLACEMENT_SHORT_LABELS[specKey];
  const suffix = specKey.split('_').slice(1).join(' ');
  if (suffix) return suffix.charAt(0).toUpperCase() + suffix.slice(1);
  return spec?.label ?? specKey;
}

/** e.g. "Instagram Reels" — compact, consistent tab label. */
export function placementDisplayName(specKey: string, spec?: PlatformPlacementSpec): string {
  const platform = platformFromKey(specKey, spec);
  if (platform === 'other') return spec?.label ?? specKey;
  return `${PLATFORM_NAMES[platform]} ${placementShortLabel(specKey, spec)}`;
}

function formatDuration(seconds?: number | null): string | null {
  if (!seconds) return null;
  if (seconds >= 3600) return `${Math.round(seconds / 3600)}h`;
  if (seconds >= 60) return `${Math.round(seconds / 60)}m`;
  return `${seconds}s`;
}

/** One-line rules summary for a placement tile, e.g. "9:16 · 90s". */
export function summarizePlacementRules(spec: PlatformPlacementSpec): string {
  const parts: string[] = [];
  const ratios = spec.video?.recommended_aspect_ratios ?? spec.image?.recommended_aspect_ratios;
  if (ratios?.length) parts.push(ratios[0]);
  const dur = formatDuration(spec.video?.max_duration_sec);
  if (dur) parts.push(dur);
  else if (spec.supports_carousel) parts.push(`${spec.max_media_items} imgs`);
  return parts.join(' · ');
}

export function supportsPostType(spec: PlatformPlacementSpec | undefined, postType: PostType): boolean {
  return !spec || (spec.supported_post_types?.includes(postType) ?? true);
}

export const POST_TYPE_LABELS: Record<PostType, string> = {
  short_video: 'Short / Reel',
  long_video: 'Long Video',
  image_carousel: 'Image / Carousel',
};
