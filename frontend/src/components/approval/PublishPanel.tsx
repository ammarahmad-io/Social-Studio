import { CircleDashed, ExternalLink, LoaderCircle, Lock, RotateCw, Send } from 'lucide-react';
import { useState } from 'react';
import { placementDisplayName, platformFromKey } from '../../lib/platformMeta';
import { useStudioStore } from '../../store/useStudioStore';
import type { PublishVisibility } from '../../types/media';
import { PlatformIcon } from '../ui/PlatformIcon';

interface PublishPanelProps {
  placementKeys: string[];
  onOpenAccounts: () => void;
}

const VISIBILITY_OPTIONS: { value: PublishVisibility; label: string; hint: string }[] = [
  { value: 'private', label: 'Private', hint: 'Only you can see it (best for testing)' },
  { value: 'unlisted', label: 'Unlisted', hint: 'Anyone with the link' },
  { value: 'public', label: 'Public', hint: 'Visible to everyone immediately' },
];

function StatusPill({ status }: { status: string }) {
  switch (status) {
    case 'published':
      return <span className="chip bg-emerald-50 text-emerald-700">Published</span>;
    case 'failed':
      return <span className="chip bg-rose-50 text-rose-600">Failed</span>;
    case 'publishing':
      return (
        <span className="chip bg-indigo-50 text-indigo-600">
          <LoaderCircle size={11} className="animate-spin" /> Publishing
        </span>
      );
    default:
      return (
        <span className="chip bg-slate-100 text-slate-500">
          <CircleDashed size={11} /> Ready
        </span>
      );
  }
}

export function PublishPanel({ placementKeys, onOpenAccounts }: PublishPanelProps) {
  const {
    activePostId,
    specs,
    connectedAccounts,
    isPublishing,
    publishResults,
    pipelineTargets,
    pipelineStatus,
    publishPost,
  } = useStudioStore();

  const [visibility, setVisibility] = useState<PublishVisibility>('private');
  const [retryingKey, setRetryingKey] = useState<string | null>(null);

  const locked = pipelineStatus !== 'approved';
  const youtubeAccount = connectedAccounts.find((a) => a.platform === 'youtube' && a.is_active);
  const hasYouTubePlacement = placementKeys.some((k) => platformFromKey(k, specs[k]) === 'youtube');
  const accountIds = youtubeAccount ? { youtube: youtubeAccount.id } : undefined;

  const handlePublishAll = async () => {
    if (!activePostId) return;
    await publishPost(activePostId, { placement_keys: placementKeys, visibility, account_ids: accountIds });
  };

  const handleRetryTarget = async (specKey: string) => {
    if (!activePostId) return;
    setRetryingKey(specKey);
    await publishPost(activePostId, { placement_keys: [specKey], visibility, account_ids: accountIds });
    setRetryingKey(null);
  };

  return (
    <section className="card p-5" aria-labelledby="publish-title">
      <div className="mb-4 flex items-center justify-between">
        <h2 id="publish-title" className="card-title text-base">
          Publish
        </h2>
        {locked && (
          <span className="chip bg-slate-100 text-slate-500">
            <Lock size={11} /> After approval
          </span>
        )}
      </div>

      {!locked && (
        <div className="mb-4 space-y-3">
          {hasYouTubePlacement && (
            <div className="flex items-center justify-between gap-2 rounded-2xl bg-indigo-50/70 px-3 py-2.5 text-xs">
              {youtubeAccount ? (
                <span className="min-w-0 truncate text-ink">
                  <span className="mr-1.5 inline-block h-2 w-2 rounded-full bg-emerald-500" />
                  <strong>{youtubeAccount.account_name}</strong>
                </span>
              ) : (
                <span className="text-amber-700">Connect YouTube to publish videos.</span>
              )}
              <button
                type="button"
                onClick={onOpenAccounts}
                className="shrink-0 font-semibold text-indigo-600 hover:text-indigo-700"
              >
                {youtubeAccount ? 'Manage' : 'Connect'}
              </button>
            </div>
          )}

          <div>
            <p className="mb-1.5 text-xs font-semibold text-ink">Who can see it?</p>
            <div role="radiogroup" aria-label="Visibility" className="grid grid-cols-3 gap-1 rounded-2xl bg-indigo-50/80 p-1">
              {VISIBILITY_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  role="radio"
                  aria-checked={visibility === opt.value}
                  title={opt.hint}
                  disabled={isPublishing}
                  onClick={() => setVisibility(opt.value)}
                  className={`rounded-xl py-1.5 text-xs font-semibold transition ${
                    visibility === opt.value ? 'bg-white text-indigo-600 shadow-sm' : 'text-muted hover:text-ink'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            <p className="mt-1 text-[11px] text-muted">
              {VISIBILITY_OPTIONS.find((o) => o.value === visibility)?.hint}
            </p>
          </div>

          <button
            type="button"
            onClick={() => void handlePublishAll()}
            disabled={isPublishing || placementKeys.length === 0}
            className="btn-primary w-full"
          >
            {isPublishing && !retryingKey ? (
              <>
                <LoaderCircle size={16} className="animate-spin" /> Publishing…
              </>
            ) : (
              <>
                <Send size={15} /> Publish now
              </>
            )}
          </button>
        </div>
      )}

      <ul className="space-y-1.5">
        {placementKeys.map((key) => {
          const spec = specs[key];
          const target = pipelineTargets[key];
          const receipt = publishResults[key];
          const isRetrying = retryingKey === key;
          const rawStatus = receipt?.publish_status || target?.publish_status || 'approved';
          const status = isRetrying || (isPublishing && !retryingKey && rawStatus !== 'published') ? 'publishing' : rawStatus;
          const publishedUrl = receipt?.published_url || target?.published_url || null;
          const errMsg = receipt?.error_message || target?.error_message || null;

          return (
            <li key={key} className="rounded-2xl border border-indigo-50 bg-white/80 px-3 py-2.5">
              <div className="flex items-center gap-2.5">
                <PlatformIcon platform={platformFromKey(key, spec)} size="sm" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs font-semibold text-ink">
                    {placementDisplayName(key, spec)}
                  </span>
                  {publishedUrl && (
                    <a
                      href={publishedUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex max-w-full items-center gap-1 truncate text-[11px] font-medium text-indigo-600 hover:underline"
                    >
                      View post <ExternalLink size={10} />
                    </a>
                  )}
                </span>
                {locked ? (
                  <span className="chip bg-slate-100 text-slate-500">Pending</span>
                ) : (
                  <StatusPill status={status} />
                )}
              </div>
              {!locked && rawStatus === 'failed' && (
                <div className="mt-2 flex items-start justify-between gap-2">
                  {errMsg && <p className="text-[11px] leading-snug text-rose-600">{errMsg}</p>}
                  <button
                    type="button"
                    onClick={() => void handleRetryTarget(key)}
                    disabled={isPublishing}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-rose-50 px-2 py-1 text-[11px] font-semibold text-rose-600 hover:bg-rose-100 disabled:opacity-50"
                  >
                    <RotateCw size={11} /> Retry
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default PublishPanel;
