import { ArrowRight, Film, HardDriveDownload, Images, LoaderCircle, MonitorPlay, PenSquare, RefreshCw } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { apiFetch } from '../lib/api';
import { describeJobStatus, LIGHT_TONE_CLASSES, timeAgo } from '../lib/jobStatus';
import { POST_TYPE_LABELS } from '../lib/platformMeta';
import { useStudioStore } from '../store/useStudioStore';
import type { PostType } from '../types/specs';
import { PageHeader } from '../components/ui/PageHeader';
import { SkeletonRows } from '../components/ui/Skeleton';

const TYPE_ICON = { short_video: Film, long_video: MonitorPlay, image_carousel: Images } as const;

type Filter = 'all' | 'review' | 'approved' | 'published' | 'other';
const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'review', label: 'Needs review' },
  { key: 'approved', label: 'Approved' },
  { key: 'published', label: 'Published' },
  { key: 'other', label: 'In progress / other' },
];

export function jobMatchesFilter(status: string, filter: Filter): boolean {
  switch (filter) {
    case 'all':
      return true;
    case 'review':
      return status === 'awaiting_approval';
    case 'approved':
      return status === 'approved';
    case 'published':
      return status === 'published' || status === 'partially_published';
    default:
      return !['awaiting_approval', 'approved', 'published', 'partially_published'].includes(status);
  }
}

function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function JobsPage() {
  const {
    recentPosts,
    recentPostsLoading,
    activePostId,
    restoringPostId,
    pipelineError,
    fetchRecentPosts,
    restorePipelinePost,
    setRestoredMediaAssets,
    setWorkspaceView,
  } = useStudioStore();

  const [filter, setFilter] = useState<Filter>('all');
  const [deletingPostId, setDeletingPostId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    void fetchRecentPosts();
  }, [fetchRecentPosts]);

  const visible = useMemo(
    () => recentPosts.filter((p) => jobMatchesFilter(p.status, filter)),
    [recentPosts, filter],
  );

  const counts = useMemo(() => {
    const c: Record<Filter, number> = { all: 0, review: 0, approved: 0, published: 0, other: 0 };
    for (const p of recentPosts) {
      for (const f of FILTERS) if (jobMatchesFilter(p.status, f.key)) c[f.key] += 1;
    }
    return c;
  }, [recentPosts]);

  const handleFreeMedia = async (postId: string) => {
    setDeletingPostId(postId);
    setNotice(null);
    try {
      const res = await apiFetch<{ deleted_assets: number; freed_bytes: number }>(`/api/pipeline/${postId}/media`, {
        method: 'DELETE',
      });
      setNotice(
        res.deleted_assets > 0
          ? `Removed ${res.deleted_assets} media file(s), ${formatBytes(res.freed_bytes)} freed. The SEO copy is kept.`
          : 'This job has no stored media files left.',
      );
      if (postId === activePostId) setRestoredMediaAssets([]);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Failed to delete job media.');
    } finally {
      setDeletingPostId(null);
    }
  };

  const showSkeleton = recentPostsLoading && recentPosts.length === 0;
  const isRestoring = restoringPostId !== null;

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        eyebrow="Workspace"
        title="Recent jobs"
        description="Pick up any saved job right where you left off. Everything is saved automatically."
        actions={
          <>
            <button
              type="button"
              onClick={() => void fetchRecentPosts()}
              disabled={recentPostsLoading}
              className="btn-ghost"
            >
              <RefreshCw size={15} className={recentPostsLoading ? 'animate-spin' : ''} />
              {recentPostsLoading ? 'Refreshing…' : 'Refresh'}
            </button>
            <button type="button" onClick={() => setWorkspaceView('composer')} className="btn-primary">
              <PenSquare size={15} /> New post
            </button>
          </>
        }
      />

      <div className="flex gap-1.5 overflow-x-auto pb-1" role="tablist" aria-label="Filter jobs">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            type="button"
            role="tab"
            aria-selected={filter === f.key}
            onClick={() => setFilter(f.key)}
            className={`shrink-0 rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
              filter === f.key ? 'bg-slate-900 text-white' : 'bg-white/80 text-muted hover:text-ink'
            }`}
          >
            {f.label}
            <span className={`ml-1.5 ${filter === f.key ? 'text-white/60' : 'text-muted/70'}`}>{counts[f.key]}</span>
          </button>
        ))}
      </div>

      {notice && (
        <p className="rounded-2xl bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800" role="status">
          {notice}
        </p>
      )}
      {pipelineError && !isRestoring && (
        <p className="rounded-2xl bg-rose-50 px-4 py-2.5 text-sm text-rose-700" role="alert">
          {pipelineError}
        </p>
      )}

      <section className="card p-3 sm:p-4">
        {showSkeleton ? (
          <SkeletonRows count={6} label="Loading your jobs" />
        ) : visible.length === 0 ? (
          <div className="flex flex-col items-center px-6 py-14 text-center">
            <p className="text-base font-bold text-ink">
              {recentPosts.length === 0 ? 'No jobs yet' : 'Nothing in this filter'}
            </p>
            <p className="mt-1 text-sm text-muted">
              {recentPosts.length === 0
                ? 'Upload a video in the Composer and start an AI analysis. It will show up here.'
                : 'Try another filter above.'}
            </p>
          </div>
        ) : (
          <ul className="divide-y divide-indigo-50">
            {visible.map((post) => {
              const info = describeJobStatus(post.status);
              const Icon = TYPE_ICON[post.post_type as keyof typeof TYPE_ICON] ?? Film;
              const opening = restoringPostId === post.id;
              const isCurrent = post.id === activePostId;
              return (
                <li key={post.id} className="py-1 first:pt-0 last:pb-0">
                  <div
                    className={`group flex flex-col gap-3 rounded-2xl p-3 transition sm:flex-row sm:items-center ${
                      opening ? 'bg-indigo-50' : 'hover:bg-indigo-50/60'
                    } ${isRestoring && !opening ? 'opacity-50' : ''}`}
                  >
                    <button
                      type="button"
                      onClick={() => void restorePipelinePost(post.id)}
                      disabled={isRestoring}
                      className="flex min-w-0 flex-1 items-center gap-3 text-left disabled:cursor-wait"
                    >
                      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-50 to-fuchsia-50 text-indigo-500">
                        {opening ? <LoaderCircle size={20} className="animate-spin" /> : <Icon size={20} />}
                      </span>
                      <span className="min-w-0">
                        <span className="flex items-center gap-2">
                          <span className="truncate text-sm font-semibold text-ink" title={post.preview_title}>
                            {post.preview_title}
                          </span>
                          {isCurrent && <span className="chip shrink-0 bg-indigo-100 text-indigo-700">Open now</span>}
                        </span>
                        <span className="mt-0.5 block text-xs text-muted">
                          {POST_TYPE_LABELS[post.post_type as PostType] ?? post.post_type}
                          {` · ${post.target_count} platform${post.target_count === 1 ? '' : 's'}`}
                          {post.updated_at ? ` · ${timeAgo(post.updated_at)}` : ''}
                        </span>
                      </span>
                    </button>

                    <div className="flex items-center justify-between gap-2 pl-14 sm:justify-end sm:pl-0">
                      <span className={`chip ${LIGHT_TONE_CLASSES[info.tone]}`}>{info.label}</span>
                      <button
                        type="button"
                        onClick={() => void handleFreeMedia(post.id)}
                        disabled={deletingPostId === post.id || isRestoring}
                        title="Delete this job's stored video/image files (keeps the SEO copy)"
                        aria-label="Free up media storage for this job"
                        className="rounded-xl p-2 text-slate-400 transition hover:bg-rose-50 hover:text-rose-500 disabled:opacity-40"
                      >
                        {deletingPostId === post.id ? (
                          <LoaderCircle size={16} className="animate-spin" />
                        ) : (
                          <HardDriveDownload size={16} />
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={() => void restorePipelinePost(post.id)}
                        disabled={isRestoring}
                        className="btn-ghost px-3 py-1.5 text-xs"
                      >
                        {opening ? (
                          <>
                            <LoaderCircle size={13} className="animate-spin" /> Opening…
                          </>
                        ) : (
                          <>
                            Open <ArrowRight size={13} />
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}

export default JobsPage;
