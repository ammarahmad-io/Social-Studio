import { describe, expect, it } from 'vitest';
import { SPECS, makeSpec } from '../../test/fixtures';
import { describeJobStatus, timeAgo } from '../jobStatus';
import {
  canStartPipeline,
  getCompatiblePlacements,
  getReadinessChecklist,
  type ReadinessInput,
} from '../pipelineReadiness';
import {
  placementDisplayName,
  placementShortLabel,
  platformFromKey,
  summarizePlacementRules,
  supportsPostType,
} from '../platformMeta';
import { formatElapsed } from '../../components/PipelineRunnerPanel';

describe('platformMeta', () => {
  it('resolves the platform from spec or key prefix', () => {
    expect(platformFromKey('instagram_reels')).toBe('instagram');
    expect(platformFromKey('x_post')).toBe('x');
    expect(platformFromKey('twitter_post')).toBe('x');
    expect(platformFromKey('custom_key', { platform: 'linkedin' })).toBe('linkedin');
    expect(platformFromKey('myspace_post')).toBe('other');
  });

  it('builds friendly placement labels', () => {
    expect(placementShortLabel('youtube_shorts')).toBe('Shorts');
    expect(placementShortLabel('pinterest_pin')).toBe('Pin');
    expect(placementDisplayName('instagram_reels', SPECS.instagram_reels)).toBe('Instagram Reels');
    expect(placementDisplayName('youtube_long', SPECS.youtube_long)).toBe('YouTube Video');
  });

  it('summarizes placement rules as ratio + duration', () => {
    expect(summarizePlacementRules(SPECS.youtube_shorts)).toBe('9:16 · 3m');
    const carousel = makeSpec({
      video: null,
      supports_carousel: true,
      max_media_items: 10,
      image: {
        allowed_mime_types: ['image/jpeg'],
        max_file_size_mb: 8,
        min_width: 0,
        min_height: 0,
        max_width: 4000,
        max_height: 4000,
        recommended_aspect_ratios: ['4:5'],
      },
    });
    expect(summarizePlacementRules(carousel)).toBe('4:5 · 10 imgs');
  });

  it('checks post-type support (missing spec counts as supported)', () => {
    expect(supportsPostType(SPECS.youtube_shorts, 'short_video')).toBe(true);
    expect(supportsPostType(SPECS.youtube_shorts, 'long_video')).toBe(false);
    expect(supportsPostType(undefined, 'long_video')).toBe(true);
  });
});

describe('pipelineReadiness', () => {
  const base: ReadinessInput = {
    confirmedAssetCount: 1,
    compatiblePlacementCount: 2,
    postType: 'short_video',
    uploading: false,
    isRunning: false,
    backendOnline: true,
  };

  it('filters selected placements to the compatible ones', () => {
    expect(
      getCompatiblePlacements(['youtube_shorts', 'youtube_long', 'instagram_reels'], SPECS, 'short_video'),
    ).toEqual(['youtube_shorts', 'instagram_reels']);
  });

  it('is ready only when every checklist item is done', () => {
    expect(canStartPipeline(base)).toBe(true);
    expect(canStartPipeline({ ...base, confirmedAssetCount: 0 })).toBe(false);
    expect(canStartPipeline({ ...base, compatiblePlacementCount: 0 })).toBe(false);
    expect(canStartPipeline({ ...base, backendOnline: false })).toBe(false);
    expect(canStartPipeline({ ...base, uploading: true })).toBe(false);
    expect(canStartPipeline({ ...base, isRunning: true })).toBe(false);
  });

  it('explains what is missing in plain language', () => {
    const items = getReadinessChecklist({ ...base, confirmedAssetCount: 0, compatiblePlacementCount: 0, postType: 'long_video' });
    expect(items.map((i) => i.label)).toEqual([
      'Studio server connected',
      'Upload a video or images',
      'Pick a platform that supports Long Video',
    ]);
  });
});

describe('jobStatus', () => {
  it('maps backend statuses to friendly labels', () => {
    expect(describeJobStatus('awaiting_approval')).toEqual({ label: 'Needs review', tone: 'amber' });
    expect(describeJobStatus('published').tone).toBe('emerald');
    expect(describeJobStatus('needs_user_note').label).toBe('Needs a note');
    expect(describeJobStatus('some_new_state').label).toBe('Some new state');
  });

  it('formats relative times', () => {
    const now = Date.parse('2026-11-27T12:00:00Z');
    expect(timeAgo('2026-11-27T11:59:30Z', now)).toBe('just now');
    expect(timeAgo('2026-11-27T11:55:00Z', now)).toBe('5m ago');
    expect(timeAgo('2026-11-27T09:00:00Z', now)).toBe('3h ago');
    expect(timeAgo('2026-11-25T12:00:00Z', now)).toBe('2d ago');
    expect(timeAgo(null, now)).toBe('');
  });
});

describe('formatElapsed', () => {
  it('formats seconds as mm:ss or hh:mm:ss', () => {
    expect(formatElapsed(72)).toBe('01:12');
    expect(formatElapsed(3725)).toBe('01:02:05');
    expect(formatElapsed(-3)).toBe('00:00');
  });
});
