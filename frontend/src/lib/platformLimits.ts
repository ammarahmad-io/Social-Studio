import type { EditableTargetDraft } from '../types/media';
import type { PlatformPlacementSpec } from '../types/specs';

const utf8Encoder = new TextEncoder();
const URL_RE = /https?:\/\/\S+/g;
const CJK_RE =
  /[\u1100-\u11FF\u2E80-\uA4CF\uAC00-\uD7AF\uF900-\uFAFF\uFE30-\uFE6F\uFF00-\uFF60\uFFE0-\uFFE6]/;
const EMOJI_RE = /\p{Extended_Pictographic}/u;
const TIMESTAMP_RE = /^(?:(\d{1,2}):)?(\d{1,2}):(\d{2})$/;

/** UTF-8 byte count — matches YouTube's 5,000-byte description limit. */
export function getUtf8ByteLength(text: string): number {
  return utf8Encoder.encode(text || '').length;
}

/** UTF-16 code unit count — matches TikTok's 2,200-rune caption limit. */
export function getUtf16RuneLength(text: string): number {
  return (text || '').length;
}

/** X (Twitter) weighted character length: URLs = 23, emojis & CJK = 2, standard = 1 (limit 280). */
export function getXWeightedLength(text: string): number {
  const input = text || '';
  let total = 0;
  let lastIndex = 0;

  for (const match of input.matchAll(URL_RE)) {
    const start = match.index ?? 0;
    const segment = input.slice(lastIndex, start);
    total += countWeightedSegment(segment);
    total += 23;
    lastIndex = start + match[0].length;
  }
  total += countWeightedSegment(input.slice(lastIndex));
  return total;
}

function countWeightedSegment(segment: string): number {
  let weight = 0;
  for (const ch of segment) {
    const cp = ch.codePointAt(0) ?? 0;
    if (cp >= 0x1f000 || EMOJI_RE.test(ch) || CJK_RE.test(ch)) {
      weight += 2;
    } else {
      weight += 1;
    }
  }
  return weight;
}

/** Exact YouTube Data API tag budget: sum(len + 2 if spaced) + (count - 1) commas <= 500. */
export function getYouTubeTagsCharBudget(tags: string[]): number {
  const clean = (tags || []).map((t) => t.trim()).filter((t) => t.length > 0);
  if (clean.length === 0) return 0;
  const tagChars = clean.reduce((sum, tag) => sum + tag.length + (tag.includes(' ') ? 2 : 0), 0);
  return tagChars + Math.max(0, clean.length - 1);
}

/** Parse MM:SS or HH:MM:SS into numeric seconds for clickable <video> seeking. */
export function parseTimestampToSeconds(ts: string): number | null {
  const trimmed = (ts || '').trim();
  const match = TIMESTAMP_RE.exec(trimmed);
  if (!match) return null;
  const hrs = match[1] ? Number(match[1]) : 0;
  const mins = Number(match[2]);
  const secs = Number(match[3]);
  if (Number.isNaN(hrs) || Number.isNaN(mins) || Number.isNaN(secs)) return null;
  if (secs >= 60) return null;
  if (match[1] && mins >= 60) return null;
  return hrs * 3600 + mins * 60 + secs;
}

export interface TargetValidationResult {
  ok: boolean;
  errors: string[];
  warnings: string[];
}

export interface CaptionMetric {
  used: number;
  limit: number;
  unit: string;
}

export function getCaptionMetric(
  specKey: string,
  caption: string,
  spec?: PlatformPlacementSpec,
): CaptionMetric {
  if (specKey === 'youtube_long' || specKey === 'youtube_shorts') {
    return {
      used: getUtf8ByteLength(caption),
      limit: spec?.max_caption_length ?? 5000,
      unit: 'UTF-8 bytes',
    };
  }
  if (specKey === 'tiktok_video') {
    return {
      used: getUtf16RuneLength(caption),
      limit: spec?.max_caption_length ?? 2200,
      unit: 'UTF-16 runes',
    };
  }
  if (specKey === 'x_post') {
    return {
      used: getXWeightedLength(caption),
      limit: spec?.max_caption_length ?? 280,
      unit: 'weighted chars',
    };
  }
  return {
    used: (caption || '').length,
    limit:
      spec?.max_caption_length ??
      (specKey === 'linkedin_post'
        ? 3000
        : specKey === 'facebook_post'
          ? 63206
          : 2200),
    unit: 'chars',
  };
}

const YT_MIN_CHAPTERS = 3;
const YT_MIN_CHAPTER_SEC = 10;

export function validateTargetDraft(
  specKey: string,
  draft: EditableTargetDraft,
  spec?: PlatformPlacementSpec,
  durationSec?: number | null,
): TargetValidationResult {
  const errors: string[] = [];
  const warnings: string[] = [];

  const title = (draft.title || '').trim();
  const caption = (draft.caption || '').trim();
  const hashtags = draft.hashtags || [];
  const youtubeTags = draft.youtube_tags || [];
  const chapters = draft.chapters || [];

  const isYouTube = specKey === 'youtube_long' || specKey === 'youtube_shorts';
  const label = spec?.label || specKey;

  if (!caption) {
    errors.push(`${label} caption/description cannot be empty.`);
  }

  // 1. Title limits & mobile truncation warning (YouTube)
  const maxTitle = spec?.max_title_length ?? (isYouTube ? 100 : null);
  if (maxTitle !== null) {
    if (!title) {
      errors.push(`${label} requires a non-empty title.`);
    } else {
      if (title.length > maxTitle) {
        errors.push(`${label} title is ${title.length} chars (max ${maxTitle}).`);
      }
      if (title.includes('<') || title.includes('>')) {
        errors.push(`${label} title cannot contain '<' or '>' characters.`);
      }
      if (title.length > 60 && title.length <= maxTitle) {
        warnings.push(
          `Title is ${title.length} chars — may truncate on mobile feeds (~60 chars).`,
        );
      }
    }
  }

  // 2. Platform-exact caption / description counter
  const metric = getCaptionMetric(specKey, draft.caption || '', spec);
  if (metric.used > metric.limit) {
    errors.push(
      `${label} exceeds limit: ${metric.used} / ${metric.limit} ${metric.unit}.`,
    );
  }

  // 3. Hashtags count & formatting
  const maxHashtags =
    spec?.max_hashtags ??
    (isYouTube ? 15 : specKey === 'x_post' ? 10 : specKey === 'linkedin_post' ? 20 : 30);
  if (hashtags.length > maxHashtags) {
    errors.push(`${label} has ${hashtags.length} hashtags (max ${maxHashtags}).`);
  }
  for (const tag of hashtags) {
    const trimmed = tag.trim();
    if (!trimmed.startsWith('#')) {
      errors.push(`Hashtag '${trimmed}' must start with '#'.`);
    }
    if (/\s/.test(trimmed)) {
      errors.push(`Hashtag '${trimmed}' cannot contain spaces.`);
    }
  }

  // 4. YouTube Keyword Tags 500-char API budget
  if (isYouTube && youtubeTags.length > 0) {
    const budget = getYouTubeTagsCharBudget(youtubeTags);
    if (budget > 500) {
      errors.push(`YouTube keyword tags use ${budget} / 500 chars.`);
    }
    const prefixed = youtubeTags.filter((t) => t.trim().startsWith('#'));
    if (prefixed.length > 0) {
      errors.push(`YouTube keyword tags must not start with '#': ${prefixed.slice(0, 2).join(', ')}.`);
    }
  }

  // 5. YouTube Chapters order validation
  if (isYouTube && chapters.length > 0) {
    const parsedSecs: number[] = [];
    let invalidFound = false;
    for (const ch of chapters) {
      const sec = parseTimestampToSeconds(ch.timestamp);
      if (sec === null) {
        errors.push(`Invalid chapter timestamp '${ch.timestamp}' (use MM:SS or HH:MM:SS).`);
        invalidFound = true;
      } else {
        parsedSecs.push(sec);
      }
    }
    if (!invalidFound && parsedSecs.length > 0) {
      if (parsedSecs[0] !== 0) {
        errors.push('YouTube chapters must start at 00:00.');
      }
      for (let i = 1; i < parsedSecs.length; i += 1) {
        if (parsedSecs[i] <= parsedSecs[i - 1]) {
          errors.push('YouTube chapter timestamps must be in strictly ascending order.');
          break;
        }
      }
      // YouTube silently ignores chapters unless there are >= 3, each >= 10s (same rule as the backend).
      // Long-form only: Shorts don't show chapters at all, so they must never block approval.
      const isLongForm = specKey === 'youtube_long';
      const hasTooShortChapter = parsedSecs.some(
        (s, i) => i > 0 && s - parsedSecs[i - 1] > 0 && s - parsedSecs[i - 1] < YT_MIN_CHAPTER_SEC,
      );
      if (isLongForm && parsedSecs.length < YT_MIN_CHAPTERS) {
        errors.push(
          `YouTube needs at least ${YT_MIN_CHAPTERS} chapters (found ${parsedSecs.length}); add more or remove them.`,
        );
      } else if (isLongForm && hasTooShortChapter) {
        errors.push(`Each YouTube chapter must be at least ${YT_MIN_CHAPTER_SEC} seconds long; merge the short ones.`);
      }
      if (
        typeof durationSec === 'number' &&
        durationSec > 0 &&
        parsedSecs[parsedSecs.length - 1] > durationSec + 5
      ) {
        errors.push(
          `Final chapter (${chapters[chapters.length - 1].timestamp}) exceeds video duration (${Math.round(durationSec)}s).`,
        );
      }
    }
  }

  // 6. Platform soft fold warnings
  if (specKey === 'linkedin_post' && caption.length > 0) {
    const firstChunk = caption.split('\n')[0] || '';
    if (firstChunk.length > 140) {
      warnings.push(
        `LinkedIn opening line is ${firstChunk.length} chars — may clip before the ~140-char '...see more' fold.`,
      );
    }
  }
  if ((specKey === 'instagram_feed' || specKey === 'instagram_reels') && caption.length > 125) {
    const firstLine = caption.split('\n')[0] || '';
    if (firstLine.length > 125) {
      warnings.push(
        `Instagram opening line is ${firstLine.length} chars — first ~125 chars show before '...more'.`,
      );
    }
  }

  return {
    ok: errors.length === 0,
    errors,
    warnings,
  };
}
