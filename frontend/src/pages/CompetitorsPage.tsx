import {
  ExternalLink,
  KeyRound,
  LoaderCircle,
  Plus,
  RefreshCw,
  Sparkles,
  Target,
  Trash2,
  TrendingUp,
} from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import { PageHeader } from '../components/ui/PageHeader';
import { Skeleton } from '../components/ui/Skeleton';
import { timeAgo } from '../lib/jobStatus';
import { useCompetitorsStore } from '../store/useCompetitorsStore';
import type { CompetitorChannel } from '../types/media';

export function formatCount(n: number | null | undefined): string {
  if (n === null || n === undefined) return '–';
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n >= 10_000_000 ? 0 : 1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(n >= 10_000 ? 0 : 1)}K`;
  return String(n);
}

function ChannelAvatar({ url, name }: { url: string | null; name: string }) {
  const [failed, setFailed] = useState(false);
  if (url && !failed) {
    return (
      <img
        src={url}
        alt=""
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
        className="h-12 w-12 shrink-0 rounded-full object-cover ring-2 ring-white"
      />
    );
  }
  return (
    <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-rose-500 to-orange-400 text-sm font-bold text-white">
      {(name || 'YT').slice(0, 2).toUpperCase()}
    </span>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-indigo-50/70 px-3 py-2">
      <p className="text-[10px] font-semibold uppercase tracking-wider text-muted">{label}</p>
      <p className="text-sm font-bold text-ink">{value}</p>
    </div>
  );
}

function CompetitorCard({ channel }: { channel: CompetitorChannel }) {
  const { setEnabled, refreshCompetitor, removeCompetitor, cache_hours } = useCompetitorsStore();
  const [busy, setBusy] = useState<'refresh' | 'toggle' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [removing, setRemoving] = useState(false);
  const ins = channel.insights;
  const morePatterns = ins
    ? [...ins.hook_and_description_patterns, ...ins.tag_and_hashtag_patterns, ...ins.format_notes]
    : [];

  const run = async (kind: 'refresh' | 'toggle', fn: () => Promise<string | null>) => {
    setBusy(kind);
    setError(await fn());
    setBusy(null);
  };

  return (
    <article className={`card p-5 sm:p-6 ${channel.enabled ? '' : 'opacity-70'}`}>
      <div className="flex flex-wrap items-start gap-4">
        <ChannelAvatar url={channel.avatar_url} name={channel.title} />
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-base font-extrabold text-ink">{channel.title}</h2>
          <a
            href={channel.channel_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:underline"
          >
            {channel.handle || 'View channel'} <ExternalLink size={11} />
          </a>
          <p className="mt-0.5 text-[11px] text-muted">
            {channel.analyzed_at
              ? `Analysed ${timeAgo(channel.analyzed_at)} · refreshes every ${cache_hours}h when used`
              : 'Not analysed yet'}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-semibold text-ink">
            <input
              type="checkbox"
              checked={channel.enabled}
              disabled={busy !== null}
              onChange={(e) => void run('toggle', () => setEnabled(channel.id, e.target.checked))}
              className="h-4 w-4 accent-indigo-500"
            />
            Use in runs
          </label>
          <button
            type="button"
            onClick={() => void run('refresh', () => refreshCompetitor(channel.id))}
            disabled={busy !== null}
            className="btn-ghost px-3 py-1.5 text-xs"
            title="Fetch the latest videos and re-analyse now"
          >
            {busy === 'refresh' ? <LoaderCircle size={14} className="animate-spin" /> : <RefreshCw size={14} />}
            {busy === 'refresh' ? 'Analysing…' : 'Refresh'}
          </button>
          <button
            type="button"
            onClick={() => setConfirmOpen(true)}
            className="rounded-xl p-2 text-muted hover:bg-rose-50 hover:text-rose-600"
            aria-label={`Remove ${channel.title}`}
          >
            <Trash2 size={16} />
          </button>
        </div>
      </div>

      {channel.stats && (
        <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Stat label="Subscribers" value={formatCount(channel.subscriber_count)} />
          <Stat label="Median views" value={formatCount(channel.stats.median_views)} />
          <Stat label="Shorts" value={`${Math.round(channel.stats.shorts_share * 100)}%`} />
          <Stat label="Uploads / week" value={channel.stats.uploads_per_week.toFixed(1)} />
        </div>
      )}

      {(error || channel.analysis_error) && (
        <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900" role="alert">
          {error || channel.analysis_error}
        </p>
      )}

      {ins && (
        <div className="mt-4 grid gap-5 lg:grid-cols-2">
          <section aria-label="What wins on this channel">
            <h3 className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-indigo-500">
              <Sparkles size={13} /> What wins on this channel
            </h3>
            <p className="text-sm leading-relaxed text-ink">{ins.summary}</p>
            {ins.title_patterns.length > 0 && (
              <ul className="mt-3 space-y-1.5">
                {ins.title_patterns.map((p) => (
                  <li key={p} className="rounded-xl bg-slate-900 px-3 py-2 font-mono text-[12px] text-indigo-100">
                    {p}
                  </li>
                ))}
              </ul>
            )}
            {morePatterns.length > 0 && (
              <details className="mt-3 text-xs text-muted">
                <summary className="cursor-pointer font-semibold text-ink hover:text-indigo-600">
                  {morePatterns.length} more patterns (hooks, tags, format)
                </summary>
                <ul className="mt-2 list-disc space-y-1 pl-4">
                  {morePatterns.map((p) => (
                    <li key={p}>{p}</li>
                  ))}
                </ul>
              </details>
            )}
          </section>

          <section aria-label="Top outliers">
            <h3 className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-indigo-500">
              <TrendingUp size={13} /> Top outliers <span className="font-medium normal-case text-muted">(vs their median)</span>
            </h3>
            <ul className="space-y-1.5">
              {channel.top_videos.slice(0, 5).map((v) => (
                <li key={v.video_id} className="flex items-center gap-2.5">
                  <span className="w-12 shrink-0 rounded-lg bg-emerald-50 py-1 text-center text-xs font-extrabold text-emerald-700">
                    {v.outlier_score !== null ? `${v.outlier_score.toFixed(1)}×` : 'new'}
                  </span>
                  <a
                    href={`https://www.youtube.com/watch?v=${v.video_id}`}
                    target="_blank"
                    rel="noreferrer"
                    className="min-w-0 flex-1 truncate text-sm text-ink hover:text-indigo-600 hover:underline"
                    title={v.title}
                  >
                    {v.title}
                  </a>
                  <span className="shrink-0 text-[11px] text-muted">
                    {formatCount(v.views)} · {v.is_short ? 'Short' : 'Long'}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      <ConfirmDialog
        open={confirmOpen}
        title={`Remove ${channel.title}?`}
        confirmLabel="Remove"
        busy={removing}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={async () => {
          setRemoving(true);
          const err = await removeCompetitor(channel.id);
          setRemoving(false);
          if (err) setError(err);
          setConfirmOpen(false);
        }}
      >
        Future runs will stop learning from this channel. Past posts aren't changed.
      </ConfirmDialog>
    </article>
  );
}

/** Settings → Competitors: saved YouTube channels the AI learns packaging from on every run. */
export function CompetitorsPage() {
  const { competitors, has_api_key, max_saved, max_per_run, loaded, loading, fetchCompetitors, addCompetitor } =
    useCompetitorsStore();
  const [input, setInput] = useState('');
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const full = competitors.length >= max_saved;

  useEffect(() => {
    if (!loaded) void fetchCompetitors();
  }, [loaded, fetchCompetitors]);

  const handleAdd = async (e: FormEvent) => {
    e.preventDefault();
    if (!input.trim()) return;
    setAdding(true);
    setError(null);
    const err = await addCompetitor(input);
    setAdding(false);
    if (err) setError(err);
    else setInput('');
  };

  return (
    <div className="mx-auto max-w-5xl space-y-5">
      <PageHeader
        eyebrow="Settings"
        title="Competitor channels"
        description={`Save YouTube channels you want to learn from. Each run studies what their best videos do differently (titles, hooks, tags) and applies that style, never their content, to your post. Up to ${max_per_run} are used per run.`}
      />

      {!has_api_key && (
        <div className="card flex items-start gap-3 border-amber-200 bg-amber-50/90 p-4" role="alert">
          <KeyRound size={18} className="mt-0.5 shrink-0 text-amber-700" />
          <p className="text-sm text-amber-900">
            Add <code className="rounded bg-amber-100 px-1">YOUTUBE_API_KEY</code> to <code>backend/.env</code> and restart
            the backend to use competitor channels. It's a free read-only key from Google Cloud (YouTube Data API v3).
          </p>
        </div>
      )}

      <form onSubmit={handleAdd} className="card space-y-2 p-5">
        <label htmlFor="competitor-input" className="flex items-center justify-between text-xs font-semibold text-ink">
          <span className="flex items-center gap-1.5">
            <Target size={14} className="text-indigo-500" /> Add a competitor
          </span>
          <span className={full ? 'text-indigo-600' : 'font-normal text-muted'}>
            {competitors.length}/{max_saved}
          </span>
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id="competitor-input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={full ? `Max ${max_saved} channels — remove one to add another` : 'youtube.com/@channel or @handle'}
            aria-label="YouTube channel link or @handle"
            disabled={full || adding || !has_api_key}
            className="input-light disabled:cursor-not-allowed disabled:opacity-60"
          />
          <button
            type="submit"
            disabled={full || adding || !has_api_key || !input.trim()}
            className="btn-primary shrink-0"
            aria-label="Add competitor"
          >
            {adding ? <LoaderCircle size={16} className="animate-spin" /> : <Plus size={16} />}
            {adding ? 'Analysing channel…' : 'Add competitor'}
          </button>
        </div>
        {adding && <p className="text-[11px] text-muted">Reading their last 50 videos and finding what wins. This can take up to a minute.</p>}
        {error && (
          <p className="text-xs font-medium text-rose-600" role="alert">
            {error}
          </p>
        )}
      </form>

      {!loaded && loading ? (
        <Skeleton className="h-64 rounded-3xl" />
      ) : competitors.length === 0 ? (
        <section className="card flex flex-col items-center px-6 py-12 text-center">
          <Target size={28} className="text-indigo-400" />
          <h2 className="mt-3 text-lg font-extrabold text-ink">No competitors saved yet</h2>
          <p className="mt-1 max-w-md text-sm text-muted">
            Add 2–3 channels in your niche whose videos do well. The AI will learn their winning title and hook patterns.
          </p>
        </section>
      ) : (
        <div className="space-y-4">
          {competitors.map((c) => (
            <CompetitorCard key={c.id} channel={c} />
          ))}
        </div>
      )}
    </div>
  );
}

export default CompetitorsPage;
