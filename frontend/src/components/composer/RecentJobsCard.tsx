import { ArrowRight, Film, Images, MonitorPlay } from 'lucide-react';
import { useState } from 'react';
import { describeJobStatus, LIGHT_TONE_CLASSES, timeAgo } from '../../lib/jobStatus';
import { useStudioStore } from '../../store/useStudioStore';

const TYPE_ICON = {
  short_video: Film,
  long_video: MonitorPlay,
  image_carousel: Images,
} as const;

interface RecentJobsCardProps {
  onViewAll: () => void;
}

/** Compact list of the latest jobs so users can jump back in with one click. */
export function RecentJobsCard({ onViewAll }: RecentJobsCardProps) {
  const recentPosts = useStudioStore((s) => s.recentPosts);
  const activePostId = useStudioStore((s) => s.activePostId);
  const restorePipelinePost = useStudioStore((s) => s.restorePipelinePost);
  const [loadingId, setLoadingId] = useState<string | null>(null);

  if (recentPosts.length === 0) return null;

  const open = async (postId: string) => {
    setLoadingId(postId);
    await restorePipelinePost(postId);
    setLoadingId(null);
  };

  return (
    <section className="card p-5" aria-labelledby="recent-title">
      <div className="mb-3 flex items-center justify-between">
        <h2 id="recent-title" className="card-title">Recent jobs</h2>
        <button
          type="button"
          onClick={onViewAll}
          className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
        >
          View all <ArrowRight size={13} />
        </button>
      </div>
      <ul className="space-y-1.5">
        {recentPosts.slice(0, 4).map((post) => {
          const info = describeJobStatus(post.status);
          const Icon = TYPE_ICON[post.post_type as keyof typeof TYPE_ICON] ?? Film;
          const isActive = post.id === activePostId;
          return (
            <li key={post.id}>
              <button
                type="button"
                onClick={() => void open(post.id)}
                disabled={loadingId !== null}
                className={`flex w-full items-center gap-3 rounded-2xl p-2 text-left transition hover:bg-indigo-50/70 ${
                  isActive ? 'bg-indigo-50/80 ring-1 ring-indigo-200' : ''
                } ${loadingId === post.id ? 'animate-pulse' : ''}`}
              >
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-500">
                  <Icon size={17} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs font-semibold text-ink" title={post.preview_title}>
                    {post.preview_title}
                  </span>
                  <span className="block text-[11px] text-muted">
                    {timeAgo(post.updated_at ?? post.created_at)}
                    {post.target_count ? ` · ${post.target_count} platform${post.target_count > 1 ? 's' : ''}` : ''}
                  </span>
                </span>
                <span className={`chip shrink-0 ${LIGHT_TONE_CLASSES[info.tone]}`}>{info.label}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default RecentJobsCard;
