import { useState, type KeyboardEvent } from 'react';
import {
  getCaptionMetric,
  getYouTubeTagsCharBudget,
  parseTimestampToSeconds,
  type TargetValidationResult,
} from '../../lib/platformLimits';
import type { EditableTargetDraft } from '../../types/media';
import type { PlatformPlacementSpec } from '../../types/specs';

interface MetadataEditorPaneProps {
  specKey: string;
  spec?: PlatformPlacementSpec;
  draft: EditableTargetDraft;
  onChange: (patch: Partial<EditableTargetDraft>) => void;
  validation: TargetValidationResult;
  imageCount: number;
  activeSlideIndex: number;
  onSelectSlide: (idx: number) => void;
  onSeekToSeconds: (seconds: number) => void;
}

export function MetadataEditorPane({
  specKey,
  spec,
  draft,
  onChange,
  validation,
  imageCount,
  activeSlideIndex,
  onSelectSlide,
  onSeekToSeconds,
}: MetadataEditorPaneProps) {
  const [hashtagInput, setHashtagInput] = useState('');
  const [ytTagInput, setYtTagInput] = useState('');
  const [copiedPinned, setCopiedPinned] = useState(false);

  const isYouTube = specKey === 'youtube_long' || specKey === 'youtube_shorts';
  const showTitle = isYouTube || spec?.max_title_length != null;
  const maxTitle = spec?.max_title_length ?? 100;
  const maxHashtags = spec?.max_hashtags ?? (isYouTube ? 15 : 30);

  const captionMetric = getCaptionMetric(specKey, draft.caption, spec);
  const captionPct = Math.min(100, Math.round((captionMetric.used / captionMetric.limit) * 100));
  const captionOver = captionMetric.used > captionMetric.limit;

  const titleLen = draft.title.length;
  const titleHasInvalidChars = draft.title.includes('<') || draft.title.includes('>');
  const titleError = titleLen > maxTitle || titleHasInvalidChars;
  const titleWarn = !titleError && titleLen > 60;

  const ytTagBudget = getYouTubeTagsCharBudget(draft.youtube_tags);
  const ytTagPct = Math.min(100, Math.round((ytTagBudget / 500) * 100));
  const ytTagOver = ytTagBudget > 500;

  const showChapters = specKey === 'youtube_long' || draft.chapters.length > 0;
  const showAltTexts =
    imageCount > 0 ||
    specKey === 'linkedin_post' ||
    specKey === 'instagram_feed' ||
    draft.alt_texts.length > 0;
  const altSlots = Math.max(imageCount, draft.alt_texts.length);

  // Add sanitized space-free #Hashtags
  const commitHashtags = (raw: string) => {
    const tokens = raw
      .replace(/,/g, ' ')
      .split(/\s+/)
      .map((t) => t.trim().replace(/\s+/g, ''))
      .filter(Boolean)
      .map((t) => (t.startsWith('#') ? t : `#${t}`));
    if (tokens.length === 0) return;
    const existingLower = new Set(draft.hashtags.map((h) => h.toLowerCase()));
    const merged = [...draft.hashtags];
    for (const tok of tokens) {
      if (!existingLower.has(tok.toLowerCase())) {
        existingLower.add(tok.toLowerCase());
        merged.push(tok);
      }
    }
    onChange({ hashtags: merged });
    setHashtagInput('');
  };

  const handleHashtagKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' || e.key === ' ' || e.key === ',') {
      e.preventDefault();
      commitHashtags(hashtagInput);
    } else if (e.key === 'Backspace' && !hashtagInput && draft.hashtags.length > 0) {
      onChange({ hashtags: draft.hashtags.slice(0, -1) });
    }
  };

  // Add sanitized plain YouTube Keyword Tags (no #)
  const commitYouTubeTags = (raw: string) => {
    const tokens = raw
      .split(',')
      .map((t) => t.trim().replace(/^#+/, '').trim())
      .filter(Boolean);
    if (tokens.length === 0) return;
    const existingLower = new Set(draft.youtube_tags.map((t) => t.toLowerCase()));
    const merged = [...draft.youtube_tags];
    for (const tok of tokens) {
      if (!existingLower.has(tok.toLowerCase())) {
        existingLower.add(tok.toLowerCase());
        merged.push(tok);
      }
    }
    onChange({ youtube_tags: merged });
    setYtTagInput('');
  };

  const handleYtTagKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' || e.key === ',') {
      e.preventDefault();
      commitYouTubeTags(ytTagInput);
    } else if (e.key === 'Backspace' && !ytTagInput && draft.youtube_tags.length > 0) {
      onChange({ youtube_tags: draft.youtube_tags.slice(0, -1) });
    }
  };

  const handleCopyPinned = async () => {
    if (!draft.pinned_comment.trim()) return;
    try {
      await navigator.clipboard.writeText(draft.pinned_comment);
      setCopiedPinned(true);
      window.setTimeout(() => setCopiedPinned(false), 1800);
    } catch {
      /* ignore clipboard errors */
    }
  };

  return (
    <div className="space-y-5 rounded-xl border border-slate-800 bg-slate-900/70 p-5">
      {/* Live Deterministic Validation Strip */}
      <div
        className={`rounded-lg border p-3 text-xs ${
          validation.ok
            ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
            : 'border-rose-500/40 bg-rose-500/10 text-rose-200'
        }`}
      >
        <div className="flex items-center justify-between gap-2 font-semibold">
          <span>
            {validation.ok
              ? '✓ All platform limits passed'
              : `✕ ${validation.errors.length} hard limit error(s) — fix before approving`}
          </span>
          {validation.warnings.length > 0 && (
            <span className="rounded-full bg-amber-500/20 px-2 py-0.5 text-[10px] text-amber-200">
              {validation.warnings.length} tip(s)
            </span>
          )}
        </div>
        {validation.errors.length > 0 && (
          <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[11px] text-rose-200">
            {validation.errors.map((err, i) => (
              <li key={i}>{err}</li>
            ))}
          </ul>
        )}
        {validation.warnings.length > 0 && (
          <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[11px] text-amber-200">
            {validation.warnings.map((warn, i) => (
              <li key={i}>{warn}</li>
            ))}
          </ul>
        )}
      </div>

      {/* 1. Title Field (YouTube Long / Shorts) */}
      {showTitle && (
        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-xs">
            <label className="font-semibold text-slate-200">
              {spec?.label || 'Video'} Title
            </label>
            <span
              className={`font-mono ${
                titleError
                  ? 'font-semibold text-rose-400'
                  : titleWarn
                    ? 'text-amber-300'
                    : 'text-emerald-300'
              }`}
            >
              {titleLen} / {maxTitle} chars
              {titleWarn ? ' (mobile cutoff ~60)' : ''}
            </span>
          </div>
          <input
            type="text"
            value={draft.title}
            onChange={(e) => onChange({ title: e.target.value })}
            placeholder="High-CTR title (keep key hook within first 60 chars)..."
            className={`w-full rounded-lg border bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:outline-none ${
              titleError
                ? 'border-rose-500 focus:border-rose-400'
                : titleWarn
                  ? 'border-amber-500/50 focus:border-amber-400'
                  : 'border-slate-800 focus:border-indigo-500'
            }`}
          />
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className={`h-full transition-all ${
                titleError ? 'bg-rose-500' : titleWarn ? 'bg-amber-400' : 'bg-emerald-500'
              }`}
              style={{ width: `${Math.min(100, Math.round((titleLen / maxTitle) * 100))}%` }}
            />
          </div>
        </div>
      )}

      {/* 2. Description / Caption Textarea with Platform-Exact Counter */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-xs">
          <label className="font-semibold text-slate-200">
            {isYouTube ? 'YouTube Description' : `${spec?.label || specKey} Caption`}
          </label>
          <span
            className={`font-mono ${
              captionOver ? 'font-semibold text-rose-400' : 'text-slate-300'
            }`}
          >
            {captionMetric.used} / {captionMetric.limit} {captionMetric.unit}
          </span>
        </div>
        <textarea
          rows={6}
          value={draft.caption}
          onChange={(e) => onChange({ caption: e.target.value })}
          placeholder="Platform-tailored description or caption..."
          className={`w-full rounded-lg border bg-slate-950 p-3 text-sm leading-relaxed text-slate-100 placeholder-slate-500 focus:outline-none ${
            captionOver
              ? 'border-rose-500 focus:border-rose-400'
              : 'border-slate-800 focus:border-indigo-500'
          }`}
        />
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
          <div
            className={`h-full transition-all ${
              captionOver
                ? 'bg-rose-500'
                : captionPct >= 85
                  ? 'bg-amber-400'
                  : 'bg-indigo-500'
            }`}
            style={{ width: `${captionPct}%` }}
          />
        </div>
      </div>

      {/* 3. Description #Hashtags Chip Editor (SEPARATE from YouTube Keyword Tags) */}
      <div className="space-y-2">
        <div className="flex items-center justify-between text-xs">
          <label className="font-semibold text-slate-200">
            Description <span className="text-sky-300">#Hashtags</span>
          </label>
          <span
            className={`font-mono ${
              draft.hashtags.length > maxHashtags ? 'font-semibold text-rose-400' : 'text-slate-400'
            }`}
          >
            {draft.hashtags.length} / {maxHashtags}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-950 p-2">
          {draft.hashtags.map((tag) => (
            <span
              key={tag}
              className="inline-flex items-center gap-1 rounded-md border border-sky-500/30 bg-sky-500/15 px-2 py-0.5 text-xs font-medium text-sky-200"
            >
              <span>{tag}</span>
              <button
                type="button"
                onClick={() =>
                  onChange({ hashtags: draft.hashtags.filter((h) => h !== tag) })
                }
                className="text-sky-400 hover:text-rose-300"
                aria-label={`Remove ${tag}`}
              >
                ×
              </button>
            </span>
          ))}
          <input
            type="text"
            value={hashtagInput}
            onChange={(e) => setHashtagInput(e.target.value)}
            onKeyDown={handleHashtagKeyDown}
            onBlur={() => commitHashtags(hashtagInput)}
            placeholder="Type tag & press Enter or Space…"
            className="min-w-[160px] flex-1 bg-transparent px-1.5 py-0.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none"
          />
        </div>
      </div>

      {/* 4. YouTube Keyword Tags Chip Editor + Live 500-Char Budget Bar */}
      {isYouTube && (
        <div className="space-y-2 rounded-lg border border-indigo-500/25 bg-indigo-500/5 p-3">
          <div className="flex items-center justify-between text-xs">
            <label className="font-semibold text-indigo-200">
              YouTube Keyword Tags <span className="font-normal text-slate-400">(snippet.tags · no #)</span>
            </label>
            <span
              className={`font-mono ${
                ytTagOver
                  ? 'font-semibold text-rose-400'
                  : ytTagBudget >= 420
                    ? 'text-amber-300'
                    : 'text-emerald-300'
              }`}
            >
              {ytTagBudget} / 500 chars
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-950 p-2">
            {draft.youtube_tags.map((tag) => (
              <span
                key={tag}
                className="inline-flex items-center gap-1 rounded-md border border-indigo-500/30 bg-indigo-500/15 px-2 py-0.5 text-xs text-indigo-100"
              >
                <span>{tag}</span>
                <button
                  type="button"
                  onClick={() =>
                    onChange({
                      youtube_tags: draft.youtube_tags.filter((t) => t !== tag),
                    })
                  }
                  className="text-indigo-300 hover:text-rose-300"
                  aria-label={`Remove keyword tag ${tag}`}
                >
                  ×
                </button>
              </span>
            ))}
            <input
              type="text"
              value={ytTagInput}
              onChange={(e) => setYtTagInput(e.target.value)}
              onKeyDown={handleYtTagKeyDown}
              onBlur={() => commitYouTubeTags(ytTagInput)}
              placeholder="Add plain keyword (Enter or comma)…"
              className="min-w-[180px] flex-1 bg-transparent px-1.5 py-0.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none"
            />
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className={`h-full transition-all ${
                ytTagOver ? 'bg-rose-500' : ytTagPct >= 85 ? 'bg-amber-400' : 'bg-emerald-500'
              }`}
              style={{ width: `${ytTagPct}%` }}
            />
          </div>
        </div>
      )}

      {/* 5. Clickable 00:00 Chapters Editor */}
      {showChapters && (
        <div className="space-y-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-200">
              Video Chapters (click timestamp to seek preview)
            </span>
            <button
              type="button"
              onClick={() =>
                onChange({
                  chapters: [
                    ...draft.chapters,
                    {
                      timestamp: draft.chapters.length === 0 ? '00:00' : '00:30',
                      title: '',
                    },
                  ],
                })
              }
              className="rounded-md border border-slate-700 bg-slate-900 px-2 py-0.5 text-[11px] font-medium text-sky-300 hover:border-sky-500"
            >
              + Add Chapter
            </button>
          </div>
          {draft.chapters.length === 0 ? (
            <p className="text-[11px] text-slate-500">
              No chapters yet. Add one starting at 00:00.
            </p>
          ) : (
            <div className="space-y-1.5">
              {draft.chapters.map((ch, idx) => {
                const sec = parseTimestampToSeconds(ch.timestamp);
                return (
                  <div key={idx} className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={sec === null}
                      onClick={() => sec !== null && onSeekToSeconds(sec)}
                      title={sec !== null ? `Seek video to ${ch.timestamp}` : 'Invalid timestamp'}
                      className="shrink-0 rounded border border-sky-500/30 bg-sky-500/15 px-2 py-1 font-mono text-[11px] font-semibold text-sky-300 hover:bg-sky-500/25 disabled:opacity-40"
                    >
                      ▶ {ch.timestamp || '00:00'}
                    </button>
                    <input
                      type="text"
                      value={ch.timestamp}
                      onChange={(e) => {
                        const next = draft.chapters.map((item, i) =>
                          i === idx ? { ...item, timestamp: e.target.value } : item,
                        );
                        onChange({ chapters: next });
                      }}
                      placeholder="00:00"
                      className="w-20 rounded border border-slate-800 bg-slate-900 px-2 py-1 font-mono text-xs text-slate-100 focus:border-indigo-500 focus:outline-none"
                    />
                    <input
                      type="text"
                      value={ch.title}
                      onChange={(e) => {
                        const next = draft.chapters.map((item, i) =>
                          i === idx ? { ...item, title: e.target.value } : item,
                        );
                        onChange({ chapters: next });
                      }}
                      placeholder="Chapter beat title"
                      className="flex-1 rounded border border-slate-800 bg-slate-900 px-2 py-1 text-xs text-slate-100 focus:border-indigo-500 focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        onChange({
                          chapters: draft.chapters.filter((_, i) => i !== idx),
                        })
                      }
                      className="px-1.5 text-xs text-slate-500 hover:text-rose-400"
                      aria-label="Delete chapter"
                    >
                      ✕
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* 6. Ordered Slide Alt-Text Editor */}
      {showAltTexts && altSlots > 0 && (
        <div className="space-y-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3">
          <span className="text-xs font-semibold text-slate-200">
            Slide Accessibility Alt-Texts ({altSlots})
          </span>
          <div className="space-y-2">
            {Array.from({ length: altSlots }).map((_, idx) => {
              const isSelected = idx === activeSlideIndex;
              return (
                <div
                  key={idx}
                  onClick={() => onSelectSlide(idx)}
                  className={`flex items-center gap-2 rounded-lg border p-1.5 transition ${
                    isSelected
                      ? 'border-indigo-500/60 bg-indigo-500/10'
                      : 'border-slate-800/80 bg-slate-900/50'
                  }`}
                >
                  <span className="shrink-0 rounded bg-slate-800 px-2 py-0.5 text-[10px] font-semibold text-slate-300">
                    Slide {idx + 1}
                  </span>
                  <input
                    type="text"
                    value={draft.alt_texts[idx] ?? ''}
                    onChange={(e) => {
                      const next = Array.from({ length: altSlots }, (_, i) =>
                        i === idx ? e.target.value : (draft.alt_texts[i] ?? ''),
                      );
                      onChange({ alt_texts: next });
                    }}
                    placeholder={`Describe Slide ${idx + 1} for screen readers & SEO…`}
                    className="flex-1 bg-transparent px-1 text-xs text-slate-100 placeholder-slate-500 focus:outline-none"
                  />
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* 7. Pinned / First Comment & Thumbnail / Cover Text */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-xs">
            <label className="font-semibold text-slate-200">Pinned / First Comment</label>
            {draft.pinned_comment && (
              <button
                type="button"
                onClick={() => void handleCopyPinned()}
                className="text-[11px] text-sky-400 hover:text-sky-300"
              >
                {copiedPinned ? '✓ Copied' : 'Copy'}
              </button>
            )}
          </div>
          <input
            type="text"
            value={draft.pinned_comment}
            onChange={(e) => onChange({ pinned_comment: e.target.value })}
            placeholder="Engagement question or CTA link comment…"
            className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
        </div>

        <div className="space-y-1.5">
          <label className="block text-xs font-semibold text-slate-200">
            Thumbnail / Cover Text
          </label>
          <input
            type="text"
            value={draft.thumbnail_text}
            onChange={(e) => onChange({ thumbnail_text: e.target.value })}
            placeholder="3–4 word bold cover hook…"
            className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
        </div>
      </div>
    </div>
  );
}

export default MetadataEditorPane;
