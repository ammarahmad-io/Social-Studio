import { describe, expect, it } from 'vitest';
import { validateTargetDraft } from '../platformLimits';

function draft(timestamps: string[]) {
  return {
    title: 'Generative AI Explained',
    caption: 'desc',
    hashtags: [],
    youtube_tags: [],
    chapters: timestamps.map((timestamp, i) => ({ timestamp, title: `Part ${i}` })),
  } as never;
}

describe('YouTube chapter rules', () => {
  it('needs at least 3 chapters', () => {
    const r = validateTargetDraft('youtube_long', draft(['00:00', '00:30']), undefined, 122);
    expect(r.errors.some((e) => e.includes('at least 3 chapters'))).toBe(true);
  });

  it('needs each chapter to be at least 10 seconds', () => {
    const r = validateTargetDraft('youtube_long', draft(['00:00', '00:09', '00:15', '00:41']), undefined, 122);
    expect(r.errors.some((e) => e.includes('at least 10 seconds'))).toBe(true);
  });

  it('does not block YouTube Shorts (Shorts have no chapters on YouTube)', () => {
    const r = validateTargetDraft('youtube_shorts', draft(['00:00', '00:07', '00:18', '00:29']), undefined, 47);
    expect(r.errors).toEqual([]);
  });

  it('accepts valid chapters', () => {
    const r = validateTargetDraft('youtube_long', draft(['00:00', '00:15', '00:41', '01:24']), undefined, 122);
    expect(r.errors).toEqual([]);
  });
});
