import { useState } from 'react';
import { useStudioStore } from '../../store/useStudioStore';
import type { PublishVisibility } from '../../types/media';

interface PublishPanelProps {
  placementKeys: string[];
  onOpenAccounts: () => void;
}

const VISIBILITY_OPTIONS: { value: PublishVisibility; label: string; hint: string }[] = [
  { value: 'private', label: 'Private', hint: 'Recommended for testing' },
  { value: 'unlisted', label: 'Unlisted', hint: 'Accessible via link only' },
  { value: 'public', label: 'Public', hint: 'Visible to everyone immediately' },
];

export function PublishPanel({ placementKeys, onOpenAccounts }: PublishPanelProps) {
  const {
    activePostId,
    specs,
    connectedAccounts,
    isPublishing,
    publishResults,
    pipelineTargets,
    publishPost,
  } = useStudioStore();

  const [visibility, setVisibility] = useState<PublishVisibility>('private');
  const [retryingKey, setRetryingKey] = useState<string | null>(null);

  if (!activePostId) return null;

  const youtubeAccount = connectedAccounts.find(
    (a) => a.platform === 'youtube' && a.is_active,
  );
  const hasYouTubePlacement = placementKeys.some(
    (k) => k === 'youtube_long' || k === 'youtube_shorts',
  );

  const handlePublishAll = async () => {
    await publishPost(activePostId, {
      placement_keys: placementKeys,
      visibility,
      account_ids: youtubeAccount ? { youtube: youtubeAccount.id } : undefined,
    });
  };

  const handleRetryTarget = async (specKey: string) => {
    setRetryingKey(specKey);
    await publishPost(activePostId, {
      placement_keys: [specKey],
      visibility,
      account_ids: youtubeAccount ? { youtube: youtubeAccount.id } : undefined,
    });
    setRetryingKey(null);
  };

  return (
    <section className="space-y-4 rounded-xl border border-emerald-500/35 bg-slate-900/85 p-5 shadow-xl">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-semibold text-white">
              Stage 6A — Live Multi-Platform Publishing
            </h3>
            <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300 ring-1 ring-emerald-500/30">
              YouTube Ready
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Resumable upload using your approved title, description, hashtags, and YouTube keyword tags.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handlePublishAll()}
          disabled={isPublishing || placementKeys.length === 0}
          className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow transition hover:bg-emerald-500 disabled:cursor-wait disabled:opacity-60"
        >
          {isPublishing && !retryingKey ? (
            <>
              <span className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-white border-t-transparent" />
              <span>Publishing…</span>
            </>
          ) : (
            <span>🚀 Publish to Selected Platforms</span>
          )}
        </button>
      </div>

      {/* Connected YouTube Account Bar */}
      {hasYouTubePlacement && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/70 px-3.5 py-2.5 text-xs">
          {youtubeAccount ? (
            <div className="flex items-center gap-2">
              <span className="inline-block h-2 w-2 rounded-full bg-emerald-400" />
              <span className="text-slate-300">YouTube Channel:</span>
              <strong className="text-white">{youtubeAccount.account_name}</strong>
              <span className="text-slate-500">({youtubeAccount.account_handle})</span>
            </div>
          ) : (
            <span className="text-amber-200">
              No YouTube channel connected yet. Connect one before publishing.
            </span>
          )}
          <button
            type="button"
            onClick={onOpenAccounts}
            className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:border-indigo-500 hover:text-white"
          >
            {youtubeAccount ? 'Manage Accounts' : 'Connect YouTube'}
          </button>
        </div>
      )}

      {/* Visibility Selector */}
      <div className="space-y-1.5">
        <span className="text-xs font-semibold text-slate-300">Video Visibility</span>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          {VISIBILITY_OPTIONS.map((opt) => {
            const active = visibility === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                onClick={() => setVisibility(opt.value)}
                disabled={isPublishing}
                className={`rounded-lg border p-2.5 text-left transition ${
                  active
                    ? 'border-emerald-500 bg-emerald-500/15 text-white'
                    : 'border-slate-800 bg-slate-950/60 text-slate-300 hover:border-slate-700'
                }`}
              >
                <div className="text-xs font-semibold">{opt.label}</div>
                <div className="mt-0.5 text-[10px] text-slate-400">{opt.hint}</div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Per-Target Publish Receipts & Retry Controls */}
      <div className="space-y-2">
        {placementKeys.map((key) => {
          const spec = specs[key];
          const target = pipelineTargets[key];
          const receipt = publishResults[key];
          const status = receipt?.publish_status || target?.publish_status || 'approved';
          const publishedUrl = receipt?.published_url || target?.published_url || null;
          const videoId = receipt?.external_post_id || target?.external_post_id || null;
          const errMsg = receipt?.error_message || target?.error_message || null;

          return (
            <div
              key={key}
              className={`rounded-lg border p-3 text-xs ${
                status === 'published'
                  ? 'border-emerald-500/40 bg-emerald-500/10'
                  : status === 'failed'
                    ? 'border-rose-500/40 bg-rose-500/10'
                    : 'border-slate-800 bg-slate-950/60'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-white">{spec?.label || key}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                      status === 'published'
                        ? 'bg-emerald-500/20 text-emerald-200'
                        : status === 'failed'
                          ? 'bg-rose-500/20 text-rose-200'
                          : 'bg-slate-800 text-slate-300'
                    }`}
                  >
                    {status}
                  </span>
                  {videoId && (
                    <span className="rounded bg-slate-950/80 px-2 py-0.5 font-mono text-[10px] text-slate-300">
                      Video ID: {videoId}
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  {publishedUrl && (
                    <a
                      href={publishedUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500"
                    >
                      Open on YouTube ↗
                    </a>
                  )}
                  {status === 'failed' && (
                    <button
                      type="button"
                      onClick={() => void handleRetryTarget(key)}
                      disabled={isPublishing}
                      className="rounded-md border border-rose-400/50 bg-rose-500/20 px-2.5 py-1 text-[11px] font-semibold text-rose-100 hover:bg-rose-500/30 disabled:opacity-50"
                    >
                      {retryingKey === key ? 'Retrying…' : '↻ Retry'}
                    </button>
                  )}
                </div>
              </div>

              {errMsg && (
                <p className="mt-1.5 text-[11px] text-rose-200">{errMsg}</p>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

export default PublishPanel;
