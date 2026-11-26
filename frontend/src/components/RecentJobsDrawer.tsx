import { useEffect, useState } from 'react';
import { apiFetch } from '../lib/api';
import { useStudioStore } from '../store/useStudioStore';

interface RecentJobsDrawerProps {
  open: boolean;
  onClose: () => void;
}

interface LocalUploadStats {
  file_count: number;
  total_bytes: number;
}

function formatBytes(bytes: number): string {
  if (bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function statusBadge(status: string): string {
  switch (status) {
    case 'awaiting_approval':
      return 'bg-amber-500/15 text-amber-300 ring-amber-500/40';
    case 'approved':
      return 'bg-emerald-500/15 text-emerald-300 ring-emerald-500/40';
    case 'needs_user_note':
    case 'failed':
      return 'bg-rose-500/15 text-rose-300 ring-rose-500/40';
    default:
      return 'bg-sky-500/15 text-sky-300 ring-sky-500/30';
  }
}

export function RecentJobsDrawer({ open, onClose }: RecentJobsDrawerProps) {
  const {
    recentPosts,
    recentPostsLoading,
    activePostId,
    fetchRecentPosts,
    restorePipelinePost,
    setRestoredMediaAssets,
  } = useStudioStore();

  const [localStats, setLocalStats] = useState<LocalUploadStats | null>(null);
  const [clearingAll, setClearingAll] = useState(false);
  const [deletingPostId, setDeletingPostId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadLocalStats = async () => {
    try {
      const stats = await apiFetch<LocalUploadStats>('/api/uploads/local-stats');
      setLocalStats(stats);
    } catch {
      /* ignore */
    }
  };

  useEffect(() => {
    if (open) {
      setNotice(null);
      void fetchRecentPosts();
      void loadLocalStats();
    }
  }, [open, fetchRecentPosts]);

  if (!open) return null;

  const handleSelectPost = async (postId: string) => {
    const ok = await restorePipelinePost(postId);
    if (ok) {
      onClose();
    }
  };

  const handleDeleteJobMedia = async (postId: string) => {
    setDeletingPostId(postId);
    setNotice(null);
    try {
      const res = await apiFetch<{
        ok: boolean;
        deleted_assets: number;
        freed_bytes: number;
      }>(`/api/pipeline/${postId}/media`, { method: 'DELETE' });
      setNotice(
        res.deleted_assets > 0
          ? `Removed ${res.deleted_assets} media file(s) (${formatBytes(res.freed_bytes)} freed). SEO copy preserved.`
          : 'No stored media files left for this job.',
      );
      if (postId === activePostId) {
        setRestoredMediaAssets([]);
      }
      await loadLocalStats();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Failed to delete job media.');
    } finally {
      setDeletingPostId(null);
    }
  };

  const handleClearAllLocal = async () => {
    setClearingAll(true);
    setNotice(null);
    try {
      const res = await apiFetch<{
        ok: boolean;
        deleted_files: number;
        freed_bytes: number;
      }>('/api/uploads/local-cleanup', { method: 'DELETE' });
      setNotice(
        `Cleared ${res.deleted_files} file(s) from backend/tmp_uploads/ (${formatBytes(res.freed_bytes)} freed).`,
      );
      setRestoredMediaAssets([]);
      await loadLocalStats();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Failed to clear tmp_uploads/.');
    } finally {
      setClearingAll(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-[#120f26]/45 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-md flex-col border-l border-white/10 bg-gradient-to-b from-[#1c1838] to-[#120f24] sm:rounded-l-[2rem] shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-white">Recent jobs</h2>
            <p className="text-xs text-slate-400">
              Pick up any saved job right where you left off.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-800 px-2.5 py-1 text-xs text-slate-400 hover:border-slate-700 hover:text-white"
          >
            ✕
          </button>
        </div>

        {notice && (
          <div className="mx-5 mt-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
            {notice}
          </div>
        )}

        <div className="flex-1 space-y-2.5 overflow-y-auto p-5">
          {recentPostsLoading && recentPosts.length === 0 ? (
            <p className="text-xs text-slate-400">Loading recent posts from Neon…</p>
          ) : recentPosts.length === 0 ? (
            <p className="rounded-lg border border-dashed border-slate-800 p-6 text-center text-xs text-slate-500">
              No pipeline jobs yet. Upload media and click Run Full AI Pipeline.
            </p>
          ) : (
            recentPosts.map((post) => {
              const isCurrent = post.id === activePostId;
              return (
                <div
                  key={post.id}
                  className={`space-y-2 rounded-xl border p-3.5 transition ${
                    isCurrent
                      ? 'border-indigo-500 bg-indigo-500/10'
                      : 'border-slate-800 bg-slate-950/60 hover:border-indigo-500/60'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => void handleSelectPost(post.id)}
                    className="w-full space-y-1.5 text-left"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="line-clamp-2 text-xs font-semibold text-white">
                        {post.preview_title}
                      </span>
                      <span
                        className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold ring-1 ${statusBadge(
                          post.status,
                        )}`}
                      >
                        {post.status}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                      <span>{post.post_type}</span>
                      <span>·</span>
                      <span>{post.target_count} target(s)</span>
                      {post.updated_at && (
                        <>
                          <span>·</span>
                          <span>{new Date(post.updated_at).toLocaleString()}</span>
                        </>
                      )}
                    </div>
                  </button>

                  <div className="flex items-center justify-between gap-2 border-t border-slate-800/70 pt-2">
                    <p className="truncate font-mono text-[10px] text-slate-500">
                      {post.thread_id ? `thread: ${post.thread_id}` : `post: ${post.id.slice(0, 8)}`}
                    </p>
                    <button
                      type="button"
                      onClick={() => void handleDeleteJobMedia(post.id)}
                      disabled={deletingPostId === post.id}
                      title="Delete this job's stored video/image files from disk/R2 (keeps SEO copy)"
                      className="shrink-0 rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] font-medium text-slate-300 hover:border-rose-500/50 hover:text-rose-300 disabled:opacity-50"
                    >
                      {deletingPostId === post.id ? 'Deleting…' : '🗑 Free Media'}
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>

        <div className="space-y-2 border-t border-slate-800 px-5 py-3">
          <button
            type="button"
            onClick={() => void handleClearAllLocal()}
            disabled={clearingAll || (localStats?.file_count ?? 0) === 0}
            className="w-full rounded-lg border border-rose-500/35 bg-rose-500/10 py-2 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/20 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {clearingAll
              ? 'Clearing tmp_uploads/…'
              : localStats
                ? `🗑 Clear backend/tmp_uploads (${localStats.file_count} files · ${formatBytes(localStats.total_bytes)})`
                : '🗑 Clear backend/tmp_uploads'}
          </button>

          <button
            type="button"
            onClick={() => {
              void fetchRecentPosts();
              void loadLocalStats();
            }}
            disabled={recentPostsLoading}
            className="w-full rounded-lg border border-slate-800 bg-slate-950 py-2 text-xs font-medium text-slate-300 hover:border-indigo-500 hover:text-white disabled:opacity-50"
          >
            {recentPostsLoading ? 'Refreshing…' : '↻ Refresh Jobs List'}
          </button>
        </div>
      </div>
    </div>
  );
}

export default RecentJobsDrawer;
