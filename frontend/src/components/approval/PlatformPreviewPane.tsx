import { useState, type RefObject } from 'react';
import { API_BASE } from '../../lib/api';
import { getXWeightedLength, parseTimestampToSeconds } from '../../lib/platformLimits';
import type { EditableTargetDraft, PipelineMediaAsset } from '../../types/media';

interface PlatformPreviewPaneProps {
  specKey: string;
  draft: EditableTargetDraft;
  mediaAssets: PipelineMediaAsset[];
  videoRef: RefObject<HTMLVideoElement | null>;
  activeSlideIndex: number;
  onSlideChange: (idx: number) => void;
  onSeekToSeconds: (seconds: number) => void;
}

const VERTICAL_SHORT_SPECS = new Set([
  'youtube_shorts',
  'instagram_reels',
  'tiktok_video',
  'facebook_reels',
]);

function resolvePreviewUrl(url: string): string {
  if (!url) return '';
  if (url.startsWith('http://') || url.startsWith('https://')) return url;
  return `${API_BASE}${url}`;
}

function renderCaptionWithTimestamps(
  text: string,
  onSeekToSeconds: (sec: number) => void,
) {
  const parts = text.split(/((?:\d{1,2}:)?\d{1,2}:\d{2})/g);
  return parts.map((part, idx) => {
    const sec = parseTimestampToSeconds(part);
    if (sec !== null) {
      return (
        <button
          key={idx}
          type="button"
          onClick={() => onSeekToSeconds(sec)}
          className="font-mono text-sky-400 underline decoration-sky-400/40 hover:text-sky-300"
        >
          {part}
        </button>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function MobileTruncatedTitle({ title }: { title: string }) {
  const safePart = title.slice(0, 60);
  const clippedPart = title.slice(60);
  return (
    <div className="space-y-1">
      <p className="text-sm font-semibold leading-snug text-white">
        <span>{safePart || 'Untitled video'}</span>
        {clippedPart && (
          <span
            className="rounded bg-amber-500/20 px-1 text-amber-300/80 line-through decoration-amber-400/50"
            title="Characters beyond ~60 may clip in YouTube mobile feeds"
          >
            {clippedPart}
          </span>
        )}
      </p>
      {clippedPart && (
        <p className="text-[10px] font-medium text-amber-300">
          ✂ Mobile cutoff (~60 chars) · Full title is {title.length}/100 chars
        </p>
      )}
    </div>
  );
}

export function PlatformPreviewPane({
  specKey,
  draft,
  mediaAssets,
  videoRef,
  activeSlideIndex,
  onSlideChange,
  onSeekToSeconds,
}: PlatformPreviewPaneProps) {
  const [showSafeZone, setShowSafeZone] = useState(false);
  const [ytViewport, setYtViewport] = useState<'mobile' | 'desktop'>('mobile');
  const [expandedFold, setExpandedFold] = useState(false);

  const videoAsset = mediaAssets.find((a) => a.mime_type.startsWith('video/')) || null;
  const imageAssets = mediaAssets.filter((a) => a.mime_type.startsWith('image/'));
  const safeSlideIdx =
    imageAssets.length > 0 ? Math.min(Math.max(0, activeSlideIndex), imageAssets.length - 1) : 0;
  const activeImage = imageAssets[safeSlideIdx] || null;
  const hashtagsLine = draft.hashtags.join(' ');

  // -------------------------------------------------------------------------
  // 1. Vertical 9:16 Short Mockup (YouTube Shorts / IG Reels / TikTok / FB Reels)
  // -------------------------------------------------------------------------
  if (VERTICAL_SHORT_SPECS.has(specKey)) {
    const platformName =
      specKey === 'youtube_shorts'
        ? 'YouTube Shorts'
        : specKey === 'instagram_reels'
          ? 'Instagram Reels'
          : specKey === 'tiktok_video'
            ? 'TikTok'
            : 'Facebook Reels';
    const isYTShorts = specKey === 'youtube_shorts';
    const shortTitle = draft.title || draft.caption.split('\n')[0] || '';
    const shortsTitleClipped = shortTitle.length > 60;

    return (
      <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-300">
              {platformName} · 9:16 Live Preview
            </h3>
            <p className="text-[11px] text-slate-500">
              Check caption readability &amp; safe-zone overlap before approving.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowSafeZone((prev) => !prev)}
            className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
              showSafeZone
                ? 'border-rose-500/60 bg-rose-500/20 text-rose-200'
                : 'border-slate-700 bg-slate-950 text-slate-300 hover:border-indigo-500'
            }`}
          >
            {showSafeZone ? '◉ Safe-Zone Overlay ON' : '○ Safe-Zone Overlay'}
          </button>
        </div>

        {/* 9:16 Phone Shell */}
        <div className="relative mx-auto aspect-[9/16] w-full max-w-[310px] overflow-hidden rounded-[26px] border-4 border-slate-800 bg-black shadow-2xl">
          {videoAsset ? (
            <video
              ref={videoRef}
              src={resolvePreviewUrl(videoAsset.preview_url)}
              controls
              playsInline
              className="h-full w-full object-cover"
            />
          ) : activeImage ? (
            <img
              src={resolvePreviewUrl(activeImage.preview_url)}
              alt={draft.alt_texts[safeSlideIdx] || activeImage.filename}
              className="h-full w-full object-cover"
            />
          ) : (
            <div className="flex h-full w-full items-center justify-center p-6 text-center text-xs text-slate-500">
              No video preview loaded yet.
            </div>
          )}

          {/* Safe-Zone Danger Overlays */}
          {showSafeZone && (
            <div className="pointer-events-none absolute inset-0 z-20">
              {/* Top status bar danger zone */}
              <div className="absolute inset-x-0 top-0 h-[12%] border-b border-dashed border-amber-400/70 bg-amber-500/20 px-2 py-1 text-[9px] font-semibold uppercase tracking-wide text-amber-200">
                Top UI / Notch Danger Zone
              </div>
              {/* Right action icons danger zone */}
              <div className="absolute bottom-[18%] right-0 top-[35%] w-[20%] border-l border-dashed border-rose-400/80 bg-rose-500/25 p-1 text-center text-[9px] font-semibold text-rose-100">
                Icons
              </div>
              {/* Bottom caption & nav danger zone */}
              <div className="absolute inset-x-0 bottom-0 h-[28%] border-t border-dashed border-rose-400/80 bg-rose-500/25 px-2 py-1 text-[9px] font-semibold uppercase tracking-wide text-rose-100">
                Bottom Caption &amp; Nav Danger Zone
              </div>
            </div>
          )}

          {/* Right-side mock action column */}
          <div className="pointer-events-none absolute bottom-24 right-2.5 z-10 flex flex-col items-center gap-3 text-white/90 drop-shadow">
            <div className="flex flex-col items-center text-[10px]">
              <span className="text-base">♥</span>
              <span>1.2K</span>
            </div>
            <div className="flex flex-col items-center text-[10px]">
              <span className="text-base">💬</span>
              <span>84</span>
            </div>
            <div className="flex flex-col items-center text-[10px]">
              <span className="text-base">↗</span>
              <span>Share</span>
            </div>
          </div>

          {/* Bottom live caption / title overlay */}
          <div className="pointer-events-none absolute inset-x-0 bottom-10 z-10 bg-gradient-to-t from-black/90 via-black/55 to-transparent px-3 pb-3 pt-8 text-left text-white">
            <div className="mb-1 flex items-center gap-1.5">
              <span className="inline-block h-5 w-5 rounded-full bg-indigo-500/80" />
              <span className="text-[11px] font-semibold">@yourchannel</span>
            </div>
            {isYTShorts ? (
              <p className="text-xs font-semibold leading-snug">
                {shortsTitleClipped ? `${shortTitle.slice(0, 60)}…` : shortTitle || 'Shorts title…'}
              </p>
            ) : (
              <p className="line-clamp-2 text-[11px] leading-snug text-slate-100">
                {draft.caption || 'Caption preview…'}
              </p>
            )}
            {hashtagsLine && (
              <p className="mt-0.5 truncate text-[10px] font-medium text-sky-300">
                {hashtagsLine}
              </p>
            )}
          </div>
        </div>

        {/* Dedicated YouTube Shorts Mobile Title Cutoff Breakdown */}
        {isYTShorts && draft.title && (
          <div className="rounded-lg border border-slate-800 bg-slate-950/80 p-3">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
              Mobile Feed Title Truncation Check
            </span>
            <div className="mt-1">
              <MobileTruncatedTitle title={draft.title} />
            </div>
          </div>
        )}
      </div>
    );
  }

  // -------------------------------------------------------------------------
  // 2. YouTube Long-Form 16:9 Mockup (Mobile / Desktop Toggle + ~60-char Cutoff)
  // -------------------------------------------------------------------------
  if (specKey === 'youtube_long') {
    const foldChars = 157;
    const isLongDesc = draft.caption.length > foldChars;
    const visibleDesc =
      expandedFold || !isLongDesc ? draft.caption : `${draft.caption.slice(0, foldChars)}…`;

    return (
      <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-300">
            YouTube Long-Form · 16:9 Preview
          </h3>
          <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
            <button
              type="button"
              onClick={() => setYtViewport('mobile')}
              className={`rounded-md px-2.5 py-1 font-medium transition ${
                ytViewport === 'mobile'
                  ? 'bg-indigo-600 text-white'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              Mobile
            </button>
            <button
              type="button"
              onClick={() => setYtViewport('desktop')}
              className={`rounded-md px-2.5 py-1 font-medium transition ${
                ytViewport === 'desktop'
                  ? 'bg-indigo-600 text-white'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              Desktop
            </button>
          </div>
        </div>

        <div
          className={`mx-auto overflow-hidden rounded-xl border border-slate-800 bg-slate-950 shadow-xl transition-all ${
            ytViewport === 'mobile' ? 'max-w-[360px]' : 'w-full'
          }`}
        >
          {/* 16:9 Video Player */}
          <div className="relative aspect-video w-full bg-black">
            {videoAsset ? (
              <video
                ref={videoRef}
                src={resolvePreviewUrl(videoAsset.preview_url)}
                controls
                playsInline
                className="h-full w-full object-contain"
              />
            ) : (
              <div className="flex h-full w-full items-center justify-center text-xs text-slate-500">
                No video loaded
              </div>
            )}
            {draft.thumbnail_text && (
              <span className="pointer-events-none absolute left-2.5 top-2.5 rounded bg-black/75 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-amber-300">
                Thumb: {draft.thumbnail_text}
              </span>
            )}
          </div>

          <div className="space-y-3 p-3.5">
            {ytViewport === 'mobile' ? (
              <MobileTruncatedTitle title={draft.title} />
            ) : (
              <div className="space-y-1">
                <h4 className="text-sm font-semibold leading-snug text-white">
                  {draft.title || 'Untitled YouTube Video'}
                </h4>
                {draft.title.length > 60 && (
                  <p className="text-[10px] text-amber-300">
                    Tip: chars 61–{draft.title.length} may clip on mobile feeds.
                  </p>
                )}
              </div>
            )}

            {/* Channel row */}
            <div className="flex items-center justify-between border-y border-slate-800/80 py-2 text-xs">
              <div className="flex items-center gap-2">
                <div className="h-7 w-7 rounded-full bg-gradient-to-br from-indigo-500 to-violet-600" />
                <div>
                  <p className="font-semibold text-white">Your Studio Channel</p>
                  <p className="text-[10px] text-slate-400">Just now · Public</p>
                </div>
              </div>
              <span className="rounded-full bg-white px-3 py-1 text-[11px] font-semibold text-slate-950">
                Subscribe
              </span>
            </div>

            {/* Description with ~157-char ...more fold & clickable timestamps */}
            <div className="rounded-lg bg-slate-900/90 p-3 text-xs leading-relaxed text-slate-200">
              <p className="whitespace-pre-wrap break-words">
                {renderCaptionWithTimestamps(visibleDesc || 'Description preview…', onSeekToSeconds)}
              </p>
              {hashtagsLine && (expandedFold || !isLongDesc) && (
                <p className="mt-2 font-medium text-sky-400">{hashtagsLine}</p>
              )}
              {isLongDesc && (
                <button
                  type="button"
                  onClick={() => setExpandedFold((prev) => !prev)}
                  className="mt-1.5 text-[11px] font-semibold text-slate-300 hover:text-white"
                >
                  {expandedFold ? 'Show less' : '…more (157-char fold)'}
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }

  // -------------------------------------------------------------------------
  // 3. LinkedIn Post Mockup (140-char "...see more" fold + Interactive Carousel)
  // -------------------------------------------------------------------------
  if (specKey === 'linkedin_post') {
    const foldChars = 140;
    const isFolded = !expandedFold && draft.caption.length > foldChars;
    const displayCaption = isFolded ? `${draft.caption.slice(0, foldChars)}…` : draft.caption;

    return (
      <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-300">
          LinkedIn Feed · Live Preview
        </h3>

        <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950 shadow-xl">
          {/* Creator Header */}
          <div className="flex items-center gap-2.5 p-3.5">
            <div className="flex h-10 w-10 items-center justify-center rounded-full bg-indigo-600 text-xs font-bold text-white">
              SS
            </div>
            <div className="text-xs">
              <p className="font-semibold text-white">Social Studio Creator</p>
              <p className="text-[11px] text-slate-400">Building AI workflows · Just now · 🌐</p>
            </div>
          </div>

          {/* Caption with 140-char ...see more fold */}
          <div className="px-3.5 pb-3 text-xs leading-relaxed text-slate-200">
            <p className="whitespace-pre-wrap break-words">
              {displayCaption || 'LinkedIn post body…'}
            </p>
            {hashtagsLine && !isFolded && (
              <p className="mt-2 font-medium text-sky-400">{hashtagsLine}</p>
            )}
            {draft.caption.length > foldChars && (
              <button
                type="button"
                onClick={() => setExpandedFold((prev) => !prev)}
                className="mt-1 text-[11px] font-semibold text-slate-400 hover:text-white"
              >
                {expandedFold ? 'see less' : '…see more (~140-char fold)'}
              </button>
            )}
          </div>

          {/* Multi-Image Carousel Viewer */}
          {imageAssets.length > 0 && activeImage && (
            <div className="relative border-y border-slate-800 bg-black">
              <img
                src={resolvePreviewUrl(activeImage.preview_url)}
                alt={draft.alt_texts[safeSlideIdx] || activeImage.filename}
                className="mx-auto max-h-[360px] w-full object-contain"
              />
              {imageAssets.length > 1 && (
                <>
                  <button
                    type="button"
                    onClick={() =>
                      onSlideChange((safeSlideIdx - 1 + imageAssets.length) % imageAssets.length)
                    }
                    className="absolute left-2 top-1/2 -translate-y-1/2 rounded-full bg-black/70 px-2.5 py-1.5 text-xs font-bold text-white hover:bg-black"
                    aria-label="Previous slide"
                  >
                    ‹
                  </button>
                  <button
                    type="button"
                    onClick={() => onSlideChange((safeSlideIdx + 1) % imageAssets.length)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full bg-black/70 px-2.5 py-1.5 text-xs font-bold text-white hover:bg-black"
                    aria-label="Next slide"
                  >
                    ›
                  </button>
                  <span className="absolute right-3 top-3 rounded-full bg-black/75 px-2.5 py-0.5 text-[11px] font-semibold text-white">
                    Slide {safeSlideIdx + 1} / {imageAssets.length}
                  </span>
                </>
              )}
              {draft.alt_texts[safeSlideIdx] && (
                <div className="border-t border-slate-800 bg-slate-900/90 px-3 py-1.5 text-[11px] text-slate-300">
                  <span className="font-semibold text-emerald-300">ALT: </span>
                  {draft.alt_texts[safeSlideIdx]}
                </div>
              )}
            </div>
          )}

          {/* Reactions Bar */}
          <div className="flex items-center justify-around px-3 py-2.5 text-[11px] font-medium text-slate-400">
            <span>👍 Like</span>
            <span>💬 Comment</span>
            <span>🔁 Repost</span>
            <span>✈ Send</span>
          </div>
        </div>
      </div>
    );
  }

  // -------------------------------------------------------------------------
  // 4. Instagram Feed / Facebook Post / X Post Mockups
  // -------------------------------------------------------------------------
  const isX = specKey === 'x_post';
  const isIG = specKey === 'instagram_feed';
  const foldLimit = isIG ? 125 : specKey === 'facebook_post' ? 250 : 280;
  const isFolded = !isX && !expandedFold && draft.caption.length > foldLimit;
  const visibleBody = isFolded ? `${draft.caption.slice(0, foldLimit)}…` : draft.caption;
  const platformTitle = isX
    ? 'X (Twitter) · Timeline Preview'
    : isIG
      ? 'Instagram Feed · Live Preview'
      : 'Facebook Page · Live Preview';

  return (
    <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-300">
          {platformTitle}
        </h3>
        {isX && (
          <span className="font-mono text-[11px] text-slate-400">
            {getXWeightedLength(draft.caption)}/280 weighted
          </span>
        )}
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950 shadow-xl">
        <div className="flex items-center gap-2.5 p-3.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-indigo-600 text-xs font-bold text-white">
            SS
          </div>
          <div className="text-xs">
            <p className="font-semibold text-white">
              Social Studio {isX && <span className="font-normal text-slate-500">@socialstudio</span>}
            </p>
            <p className="text-[10px] text-slate-400">Just now</p>
          </div>
        </div>

        {/* For X & Facebook, text appears above media */}
        {!isIG && (
          <div className="px-3.5 pb-3 text-xs leading-relaxed text-slate-100">
            <p className="whitespace-pre-wrap break-words">{visibleBody || 'Post text…'}</p>
            {hashtagsLine && !isX && !isFolded && (
              <p className="mt-1.5 font-medium text-sky-400">{hashtagsLine}</p>
            )}
            {!isX && draft.caption.length > foldLimit && (
              <button
                type="button"
                onClick={() => setExpandedFold((prev) => !prev)}
                className="mt-1 text-[11px] font-semibold text-slate-400 hover:text-white"
              >
                {expandedFold ? 'See less' : `…See more (${foldLimit}-char fold)`}
              </button>
            )}
          </div>
        )}

        {/* Media (Video or Carousel) */}
        {videoAsset ? (
          <div className="border-y border-slate-800 bg-black">
            <video
              ref={videoRef}
              src={resolvePreviewUrl(videoAsset.preview_url)}
              controls
              playsInline
              className="mx-auto max-h-[340px] w-full object-contain"
            />
          </div>
        ) : (
          activeImage && (
            <div className="relative border-y border-slate-800 bg-black">
              <img
                src={resolvePreviewUrl(activeImage.preview_url)}
                alt={draft.alt_texts[safeSlideIdx] || activeImage.filename}
                className="mx-auto max-h-[360px] w-full object-contain"
              />
              {imageAssets.length > 1 && (
                <>
                  <button
                    type="button"
                    onClick={() =>
                      onSlideChange((safeSlideIdx - 1 + imageAssets.length) % imageAssets.length)
                    }
                    className="absolute left-2 top-1/2 -translate-y-1/2 rounded-full bg-black/70 px-2.5 py-1.5 text-xs font-bold text-white"
                  >
                    ‹
                  </button>
                  <button
                    type="button"
                    onClick={() => onSlideChange((safeSlideIdx + 1) % imageAssets.length)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full bg-black/70 px-2.5 py-1.5 text-xs font-bold text-white"
                  >
                    ›
                  </button>
                  <span className="absolute right-3 top-3 rounded-full bg-black/75 px-2.5 py-0.5 text-[11px] font-semibold text-white">
                    {safeSlideIdx + 1} / {imageAssets.length}
                  </span>
                </>
              )}
            </div>
          )
        )}

        {/* For Instagram Feed, caption sits below media */}
        {isIG && (
          <div className="space-y-1.5 p-3.5 text-xs text-slate-200">
            <div className="flex items-center gap-3 pb-1 text-sm">
              <span>♡</span>
              <span>💬</span>
              <span>↗</span>
            </div>
            <p className="whitespace-pre-wrap break-words">
              <strong className="mr-1.5 text-white">socialstudio</strong>
              {visibleBody || 'Instagram caption…'}
            </p>
            {hashtagsLine && !isFolded && (
              <p className="font-medium text-sky-400">{hashtagsLine}</p>
            )}
            {draft.caption.length > foldLimit && (
              <button
                type="button"
                onClick={() => setExpandedFold((prev) => !prev)}
                className="text-[11px] font-semibold text-slate-400 hover:text-white"
              >
                {expandedFold ? 'less' : 'more (~125-char fold)'}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default PlatformPreviewPane;
