import { ArrowLeft, Check, CheckCircle2, ExternalLink, History, PartyPopper, PenSquare } from 'lucide-react';
import { useMemo } from 'react';
import { PublishPanel } from '../components/approval/PublishPanel';
import { PageHeader } from '../components/ui/PageHeader';
import { PlatformIcon } from '../components/ui/PlatformIcon';
import { placementDisplayName, platformFromKey } from '../lib/platformMeta';
import { createEmptyDraft, useStudioStore } from '../store/useStudioStore';

function StepPill({ done, active, label, num }: { done?: boolean; active?: boolean; label: string; num: number }) {
  return (
    <span className={`flex items-center gap-2 text-xs font-semibold ${active || done ? 'text-ink' : 'text-muted'}`}>
      <span
        className={`flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-bold ${
          done
            ? 'bg-emerald-500 text-white'
            : active
              ? 'bg-gradient-to-br from-indigo-500 to-fuchsia-500 text-white'
              : 'bg-indigo-50 text-indigo-400'
        }`}
      >
        {done ? <Check size={13} strokeWidth={3} /> : num}
      </span>
      {label}
    </span>
  );
}

interface PublishPageProps {
  onOpenAccounts: () => void;
}

/** Step 3 of the flow: review the approved copy per platform, pick visibility, publish. */
export function PublishPage({ onOpenAccounts }: PublishPageProps) {
  const {
    specs,
    activePostId,
    pipelineStatus,
    pipelineTargets,
    platformDrafts,
    publishResults,
    restoringPostId,
    setWorkspaceView,
    startNewPost,
  } = useStudioStore();

  const placementKeys = useMemo(() => Object.keys(pipelineTargets), [pipelineTargets]);

  const statusOf = (key: string) => publishResults[key]?.publish_status || pipelineTargets[key]?.publish_status || '';
  const publishedKeys = placementKeys.filter((k) => statusOf(k) === 'published');
  const allPublished = placementKeys.length > 0 && publishedKeys.length === placementKeys.length;
  const somePublished = publishedKeys.length > 0;

  if (restoringPostId) {
    return <p className="card p-8 text-center text-sm text-muted">Opening job…</p>;
  }

  if (!activePostId || pipelineStatus !== 'approved' || placementKeys.length === 0) {
    return (
      <section className="card mx-auto flex max-w-xl flex-col items-center px-6 py-14 text-center">
        <h1 className="text-xl font-extrabold text-ink">Nothing to publish yet</h1>
        <p className="mt-2 max-w-sm text-sm text-muted">
          Approve a post in the Approval Studio first, or reopen an approved job from Recent Jobs.
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-2">
          <button type="button" onClick={() => setWorkspaceView('approval')} className="btn-primary">
            Go to Approval Studio
          </button>
          <button type="button" onClick={() => setWorkspaceView('jobs')} className="btn-ghost">
            <History size={15} /> Recent jobs
          </button>
        </div>
      </section>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2" aria-label="Progress">
        <StepPill num={1} label="Create" done />
        <span className="h-px w-6 bg-indigo-200" />
        <StepPill num={2} label="Review & approve" done />
        <span className="h-px w-6 bg-indigo-200" />
        <StepPill num={3} label="Publish" active={!allPublished} done={allPublished} />
      </div>

      <PageHeader
        title={allPublished ? 'Published!' : somePublished ? 'Partly published' : 'Ready to publish'}
        description={
          allPublished
            ? 'Your post is live. Links are below. It stays in Recent Jobs whenever you need it.'
            : 'Your copy is approved. Check what goes out on each platform, choose who can see it, and publish.'
        }
        actions={
          <>
            <button type="button" onClick={() => setWorkspaceView('approval')} className="btn-ghost">
              <ArrowLeft size={15} /> Back to review
            </button>
            <button type="button" onClick={startNewPost} className={allPublished ? 'btn-primary' : 'btn-ghost'}>
              <PenSquare size={15} /> Start a new post
            </button>
          </>
        }
      />

      {allPublished && (
        <div className="card flex items-center gap-3 border-emerald-200 bg-emerald-50/90 p-4" role="status">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-emerald-500 text-white">
            <PartyPopper size={19} />
          </span>
          <p className="text-sm font-semibold text-emerald-900">
            Published to {publishedKeys.length} platform{publishedKeys.length > 1 ? 's' : ''}. Nice work!
          </p>
        </div>
      )}

      <div className="grid items-start gap-5 lg:grid-cols-12">
        <section className="space-y-3 lg:col-span-7" aria-labelledby="final-copy-title">
          <h2 id="final-copy-title" className="text-xs font-bold uppercase tracking-[0.14em] text-muted">
            What will be posted
          </h2>
          {placementKeys.map((key) => {
            const spec = specs[key];
            const draft = platformDrafts[key] ?? createEmptyDraft();
            const published = statusOf(key) === 'published';
            const url = publishResults[key]?.published_url || pipelineTargets[key]?.published_url;
            const tags = [...draft.hashtags, ...draft.youtube_tags.map((t) => `#${t.replace(/\s+/g, '')}`)].slice(0, 8);
            return (
              <article key={key} className="card p-5">
                <div className="mb-3 flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <PlatformIcon platform={platformFromKey(key, spec)} size="md" />
                    <span className="text-sm font-bold text-ink">{placementDisplayName(key, spec)}</span>
                  </div>
                  {published ? (
                    <span className="chip bg-emerald-50 text-emerald-700">
                      <CheckCircle2 size={12} /> Live
                    </span>
                  ) : (
                    <span className="chip bg-indigo-50 text-indigo-600">Approved</span>
                  )}
                </div>
                {draft.title && <p className="text-base font-bold leading-snug text-ink">{draft.title}</p>}
                {draft.caption && (
                  <p className="mt-1.5 line-clamp-4 whitespace-pre-line text-sm leading-relaxed text-muted">{draft.caption}</p>
                )}
                {tags.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {tags.map((t) => (
                      <span key={t} className="chip bg-sky-50 text-sky-700">
                        {t}
                      </span>
                    ))}
                  </div>
                )}
                {url && (
                  <a
                    href={url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-3 inline-flex items-center gap-1.5 text-sm font-semibold text-indigo-600 hover:underline"
                  >
                    View live post <ExternalLink size={13} />
                  </a>
                )}
              </article>
            );
          })}
        </section>

        <div className="lg:sticky lg:top-6 lg:col-span-5">
          <PublishPanel placementKeys={placementKeys} onOpenAccounts={onOpenAccounts} />
        </div>
      </div>
    </div>
  );
}

export default PublishPage;
