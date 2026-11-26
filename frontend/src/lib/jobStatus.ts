export type StatusTone = 'amber' | 'emerald' | 'rose' | 'sky' | 'slate';

export interface JobStatusInfo {
  label: string;
  tone: StatusTone;
}

/** Map backend Post.status values to friendly labels + a colour tone. */
export function describeJobStatus(status: string): JobStatusInfo {
  switch (status) {
    case 'awaiting_approval':
      return { label: 'Needs review', tone: 'amber' };
    case 'approved':
      return { label: 'Approved', tone: 'emerald' };
    case 'published':
      return { label: 'Published', tone: 'emerald' };
    case 'partially_published':
      return { label: 'Partly published', tone: 'amber' };
    case 'needs_user_note':
      return { label: 'Needs a note', tone: 'rose' };
    case 'failed':
    case 'error':
      return { label: 'Failed', tone: 'rose' };
    case 'running':
    case 'processing':
    case 'ingesting':
      return { label: 'In progress', tone: 'sky' };
    default: {
      const text = status.replace(/_/g, ' ').trim();
      return { label: text ? text.charAt(0).toUpperCase() + text.slice(1) : 'Draft', tone: 'slate' };
    }
  }
}

export const LIGHT_TONE_CLASSES: Record<StatusTone, string> = {
  amber: 'bg-amber-50 text-amber-700',
  emerald: 'bg-emerald-50 text-emerald-700',
  rose: 'bg-rose-50 text-rose-600',
  sky: 'bg-sky-50 text-sky-700',
  slate: 'bg-slate-100 text-slate-600',
};

/** "5m ago", "3h ago", "2d ago" — falls back to a short date. */
export function timeAgo(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return '';
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return '';
  const diff = Math.max(0, Math.round((now - t) / 1000));
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)}d ago`;
  return new Date(t).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}
