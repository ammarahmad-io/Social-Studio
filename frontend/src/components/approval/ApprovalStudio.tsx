import {
  ArrowLeft,
  ArrowRight,
  Lock,
  Send,
  CheckCircle2,
  Copy,
  EyeOff,
  FileSearch,
  Undo2,
  LoaderCircle,
  PenSquare,
  RotateCw,
  Sparkles,
} from 'lucide-react';
import { useMemo, useRef, useState } from 'react';
import { validateTargetDraft } from '../../lib/platformLimits';
import { placementDisplayName, platformFromKey } from '../../lib/platformMeta';
import { createEmptyDraft, useStudioStore } from '../../store/useStudioStore';
import type { EditableTargetDraft, PipelineMediaAsset } from '../../types/media';
import { PlatformIcon } from '../ui/PlatformIcon';
import { Skeleton } from '../ui/Skeleton';
import { ContextInspectorDrawer } from './ContextInspectorDrawer';
import { MetadataEditorPane } from './MetadataEditorPane';
import { PlatformPreviewPane } from './PlatformPreviewPane';
import { CompetitorChannelsCard } from './CompetitorChannelsCard';
import { CompetitorLinksCard } from './CompetitorLinksCard';
import { QuickStatsCard } from './QuickStatsCard';

export function formatCopyPackage(label: string, draft: EditableTargetDraft): string {
  const sections: string[] = [`=== ${label} ===`];
  if (draft.title.trim()) sections.push(`TITLE:\n${draft.title.trim()}`);
  if (draft.caption.trim()) sections.push(`DESCRIPTION / CAPTION:\n${draft.caption.trim()}`);
  if (draft.chapters.length > 0) {
    sections.push(`CHAPTERS:\n${draft.chapters.map((c) => `${c.timestamp} ${c.title}`).join('\n')}`);
  }
  if (draft.hashtags.length > 0) sections.push(`HASHTAGS:\n${draft.hashtags.join(' ')}`);
  if (draft.youtube_tags.length > 0) sections.push(`YOUTUBE KEYWORD TAGS:\n${draft.youtube_tags.join(', ')}`);
  if (draft.pinned_comment.trim()) sections.push(`PINNED / FIRST COMMENT:\n${draft.pinned_comment.trim()}`);
  if (draft.thumbnail_text.trim()) sections.push(`THUMBNAIL / COVER TEXT:\n${draft.thumbnail_text.trim()}`);
  return sections.join('\n\n');
}

function NextStepCard({
  approved,
  platformCount,
  onContinue,
}: {
  approved: boolean;
  platformCount: number;
  onContinue: () => void;
}) {
  return (
    <section className="card p-5" aria-labelledby="next-step-title">
      <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-indigo-500">Next step</p>
      <h2 id="next-step-title" className="card-title mt-1 text-base">
        Publish
      </h2>
      {approved ? (
        <>
          <p className="mt-1 text-xs text-muted">
            Approved for {platformCount} platform{platformCount === 1 ? '' : 's'}. Pick who can see it and post it.
          </p>
          <button type="button" onClick={onContinue} className="btn-primary mt-4 w-full">
            <Send size={15} /> Continue to publish
          </button>
        </>
      ) : (
        <p className="mt-2 flex items-start gap-2 rounded-2xl bg-indigo-50/70 p-3 text-xs text-muted">
          <Lock size={14} className="mt-0.5 shrink-0 text-indigo-400" />
          Review the copy, then press <span className="font-semibold text-ink">Approve all</span>. You'll go straight to
          publishing.
        </p>
      )}
    </section>
  );
}

function ApprovalSkeleton() {
  return (
    <div role="status" aria-label="Opening job" className="space-y-5">
      <div className="space-y-2">
        <Skeleton className="h-3 w-24" />
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-3.5 w-80 max-w-full" />
      </div>
      <Skeleton className="h-14 w-full rounded-3xl" />
      <div className="grid gap-5 lg:grid-cols-12">
        <Skeleton className="h-[30rem] rounded-3xl lg:col-span-5 xl:col-span-4" />
        <Skeleton className="h-[30rem] rounded-3xl lg:col-span-7 xl:col-span-5" />
        <div className="space-y-5 lg:col-span-12 xl:col-span-3">
          <Skeleton className="h-60 rounded-3xl" />
          <Skeleton className="h-48 rounded-3xl" />
        </div>
      </div>
      <span className="sr-only">Opening job…</span>
    </div>
  );
}

interface ApprovalStudioProps {
  /** Kept for API compatibility; account management now lives on the Publish page. */
  onOpenAccounts?: () => void;
  onNotify: (message: string) => void;
}

export function ApprovalStudio({ onNotify }: ApprovalStudioProps) {
  const {
    specs,
    selectedPlacements,
    activePlacementTab,
    platformDrafts,
    pipelineTargets,
    pipelineStatus,
    pipelineError,
    regenerationCount,
    isResuming,
    restoringPostId,
    latestContentBrief,
    latestResearchContext,
    latestResearchTelemetry,
    restoredMediaAssets,
    uploadedAssets,
    setActivePlacementTab,
    updatePlatformDraft,
    resumePipeline,
    setWorkspaceView,
    startNewPost,
    activePostId,
  } = useStudioStore();

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [activeSlideIndex, setActiveSlideIndex] = useState(0);
  const [feedbackInput, setFeedbackInput] = useState('');
  const [pendingAction, setPendingAction] = useState<'approve' | 'regenerate' | null>(null);
  // Platforms the creator chose to leave out of this post (scoped to the job, so it resets per job).
  const [skipState, setSkipState] = useState<{ postId: string | null; keys: string[] }>({ postId: null, keys: [] });

  // Restored media (after reload/restart) wins over freshly uploaded assets.
  const mediaAssets: PipelineMediaAsset[] = useMemo(() => {
    if (restoredMediaAssets.length > 0) return restoredMediaAssets;
    return uploadedAssets
      .filter((a) => a.upload_status === 'confirmed')
      .slice()
      .sort((a, b) => a.sort_order - b.sort_order)
      .map((a) => ({
        id: a.asset_id,
        filename: a.original_filename,
        mime_type: a.mime_type,
        width: a.width,
        height: a.height,
        duration_sec: a.duration_sec,
        sort_order: a.sort_order,
        storage_provider: a.storage_provider,
        preview_url: `/api/uploads/media/${a.asset_id}`,
      }));
  }, [restoredMediaAssets, uploadedAssets]);

  const videoDurationSec =
    mediaAssets.find((a) => a.mime_type.startsWith('video/'))?.duration_sec ??
    latestContentBrief?.duration_sec ??
    null;
  const imageCount = mediaAssets.filter((a) => a.mime_type.startsWith('image/')).length;

  const placementKeys = useMemo(() => {
    const targetKeys = Object.keys(pipelineTargets);
    return targetKeys.length > 0 ? targetKeys : selectedPlacements;
  }, [pipelineTargets, selectedPlacements]);

  const activeKey = placementKeys.includes(activePlacementTab) ? activePlacementTab : (placementKeys[0] ?? '');
  const activeSpec = activeKey ? specs[activeKey] : undefined;
  const activeDraft: EditableTargetDraft = (activeKey && platformDrafts[activeKey]) || createEmptyDraft();

  // Live validation across ALL placements so Approve is safely gated.
  const validationsByKey = useMemo(() => {
    const map: Record<string, ReturnType<typeof validateTargetDraft>> = {};
    for (const key of placementKeys) {
      map[key] = validateTargetDraft(key, platformDrafts[key] || createEmptyDraft(), specs[key], videoDurationSec);
    }
    return map;
  }, [placementKeys, platformDrafts, specs, videoDurationSec]);

  const activeValidation = (activeKey && validationsByKey[activeKey]) || { ok: true, errors: [], warnings: [] };
  const awaitingApproval = pipelineStatus === 'awaiting_approval';
  const skippedKeys =
    awaitingApproval && skipState.postId === activePostId
      ? skipState.keys.filter((k) => placementKeys.includes(k))
      : [];
  const includedKeys = placementKeys.filter((k) => !skippedKeys.includes(k));
  const invalidKeys = includedKeys.filter((k) => !(validationsByKey[k]?.ok ?? true));
  const allPlacementsValid = invalidKeys.length === 0;
  // Skipping must always leave at least one platform to approve.
  const canSkip = (keys: string[]) =>
    awaitingApproval && keys.length > 0 && includedKeys.filter((k) => !keys.includes(k)).length > 0;
  const skipPlatforms = (keys: string[]) =>
    setSkipState({ postId: activePostId, keys: Array.from(new Set([...skippedKeys, ...keys])) });
  const includePlatform = (key: string) =>
    setSkipState({ postId: activePostId, keys: skippedKeys.filter((k) => k !== key) });
  const activeSkipped = skippedKeys.includes(activeKey);
  const hasTargets = Object.keys(pipelineTargets).length > 0;

  const handleSeekToSeconds = (seconds: number) => {
    const el = videoRef.current;
    if (!el) return;
    el.currentTime = seconds;
    void el.play().catch(() => {
      /* autoplay might be blocked; seeking still applied */
    });
  };

  const handleCopyPackage = async () => {
    if (!activeKey) return;
    const text = formatCopyPackage(placementDisplayName(activeKey, activeSpec), activeDraft);
    try {
      await navigator.clipboard.writeText(text);
      onNotify(`Copied ${placementDisplayName(activeKey, activeSpec)} copy to clipboard`);
    } catch {
      onNotify('Could not access the clipboard');
    }
  };

  const handleRegenerate = async () => {
    const trimmed = feedbackInput.trim();
    if (!trimmed) return;
    setPendingAction('regenerate');
    const ok = await resumePipeline('regenerate', trimmed);
    setPendingAction(null);
    if (ok) {
      setFeedbackInput('');
      onNotify('New version generated with your feedback');
    }
  };

  const handleApprove = async () => {
    setPendingAction('approve');
    const ok = await resumePipeline('approve', undefined, skippedKeys);
    setPendingAction(null);
    if (ok) {
      onNotify('Approved and saved to Recent Jobs. Now choose who can see it and publish.');
      setWorkspaceView('publish');
    }
  };

  if (restoringPostId) {
    return <ApprovalSkeleton />;
  }

  if (!hasTargets && pipelineStatus !== 'awaiting_approval' && pipelineStatus !== 'approved') {
    return (
      <section className="card mx-auto flex max-w-xl flex-col items-center px-6 py-14 text-center">
        <span className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500 to-fuchsia-500 text-white shadow-[var(--shadow-glow)]">
          <Sparkles size={26} />
        </span>
        <h1 className="text-xl font-extrabold text-ink">Nothing to review yet</h1>
        <p className="mt-2 max-w-sm text-sm text-muted">
          Start an AI analysis in the Composer, or reopen a saved job from Recent Jobs. Your generated posts will show up here for review.
        </p>
        <button type="button" onClick={() => setWorkspaceView('composer')} className="btn-primary mt-6">
          <PenSquare size={16} /> Go to Composer
        </button>
      </section>
    );
  }

  return (
    <div className="space-y-5 pb-28">
      {/* Header */}
      <div className="flex flex-col gap-4 xl:flex-row xl:items-end xl:justify-between">
        <div>
          <button
            type="button"
            onClick={() => setWorkspaceView('composer')}
            className="mb-2 inline-flex items-center gap-1 text-xs font-semibold text-muted hover:text-ink"
          >
            <ArrowLeft size={14} /> Composer
          </button>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-extrabold tracking-tight text-ink sm:text-3xl">Approval Studio</h1>
            {pipelineStatus === 'awaiting_approval' && (
              <span className="chip bg-amber-100 text-amber-800">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-500" /> Waiting for your approval
              </span>
            )}
            {pipelineStatus === 'approved' && (
              <span className="chip bg-emerald-100 text-emerald-800">
                <CheckCircle2 size={12} /> Approved
              </span>
            )}
            {regenerationCount > 0 && (
              <span className="chip bg-indigo-100 text-indigo-700">Revision #{regenerationCount}</span>
            )}
          </div>
          <p className="mt-1 text-sm text-muted">Review and edit your content before publishing.</p>
        </div>

        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => setInspectorOpen(true)} className="btn-ghost">
            <FileSearch size={15} /> Brief &amp; research
          </button>
          <button type="button" onClick={() => void handleCopyPackage()} className="btn-ghost">
            <Copy size={15} /> Copy text
          </button>
          {(pipelineStatus === 'approved' || pipelineStatus === 'awaiting_approval') && (
            <button type="button" onClick={startNewPost} className="btn-ghost" title="This job stays in Recent Jobs">
              <PenSquare size={15} /> New post
            </button>
          )}
        </div>
      </div>

      {pipelineStatus === 'approved' && (
        <div className="card flex flex-col gap-3 border-emerald-200 bg-emerald-50/90 p-4 sm:flex-row sm:items-center sm:justify-between" role="status">
          <p className="flex items-center gap-2.5 text-sm font-semibold text-emerald-900">
            <CheckCircle2 size={18} className="shrink-0 text-emerald-600" />
            This post is approved. The copy below is final.
          </p>
          <button type="button" onClick={() => setWorkspaceView('publish')} className="btn-primary shrink-0">
            Continue to publish <ArrowRight size={15} />
          </button>
        </div>
      )}

      {/* Platform tabs */}
      <div className="card flex flex-wrap items-center gap-1.5 p-1.5 sm:flex-nowrap">
        <div className="flex min-w-0 flex-1 gap-1.5 overflow-x-auto" role="tablist" aria-label="Platforms">
          {placementKeys.map((key) => {
            const spec = specs[key];
            const target = pipelineTargets[key];
            const val = validationsByKey[key];
            const isActive = key === activeKey;
            const isSkipped = skippedKeys.includes(key);
            const dot = isSkipped
              ? 'bg-slate-300'
              : !val?.ok
                ? 'bg-rose-500'
                : val.warnings.length > 0
                  ? 'bg-amber-400'
                  : 'bg-emerald-500';
            return (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => setActivePlacementTab(key)}
                className={`flex shrink-0 items-center gap-2 rounded-2xl py-1.5 pl-1.5 pr-3 text-xs font-semibold transition ${
                  isActive
                    ? 'bg-slate-900 text-white shadow-[0_8px_20px_-10px_rgba(22,19,43,0.8)]'
                    : 'text-ink hover:bg-indigo-50'
                } ${isSkipped ? 'opacity-55' : ''}`}
              >
                <PlatformIcon platform={platformFromKey(key, spec)} size="sm" />
                <span className={`whitespace-nowrap ${isSkipped ? 'line-through' : ''}`}>
                  {placementDisplayName(key, spec)}
                </span>
                {isSkipped ? (
                  <span className="rounded-full bg-slate-200 px-1.5 py-0.5 text-[10px] font-bold text-slate-600">
                    Skipped
                  </span>
                ) : (
                  target && (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                        isActive ? 'bg-white/15 text-white' : 'bg-indigo-50 text-indigo-600'
                      }`}
                    >
                      {target.seo_score}
                    </span>
                  )
                )}
                <span
                  className={`h-1.5 w-1.5 rounded-full ${dot}`}
                  title={isSkipped ? 'Skipped' : val?.ok ? 'Within limits' : 'Over a platform limit'}
                />
              </button>
            );
          })}
        </div>
        {awaitingApproval && activeKey && (activeSkipped || canSkip([activeKey])) && (
          <button
            type="button"
            onClick={() => (activeSkipped ? includePlatform(activeKey) : skipPlatforms([activeKey]))}
            className="btn-ghost shrink-0 px-3 py-1.5 text-xs"
            title={
              activeSkipped
                ? 'Post to this platform again'
                : "Leave this platform out of the post. It won't be approved or published."
            }
          >
            {activeSkipped ? <Undo2 size={14} /> : <EyeOff size={14} />}
            {activeSkipped ? 'Include this platform' : 'Skip this platform'}
          </button>
        )}
      </div>

      {activeSkipped && (
        <div className="rounded-2xl border border-slate-200 bg-slate-50 p-3 text-sm text-slate-600" role="status">
          <b>{placementDisplayName(activeKey, activeSpec)}</b> is skipped. It won't be approved or published with this
          post.
        </div>
      )}

      {pipelineError && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">
          {pipelineError}
        </div>
      )}

      {/* Studio grid */}
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
        <div className="lg:sticky lg:top-6 lg:col-span-5 xl:col-span-4">
          <div className="card-dark p-2">
            <PlatformPreviewPane
              specKey={activeKey}
              draft={activeDraft}
              mediaAssets={mediaAssets}
              videoRef={videoRef}
              activeSlideIndex={activeSlideIndex}
              onSlideChange={setActiveSlideIndex}
              onSeekToSeconds={handleSeekToSeconds}
            />
          </div>
        </div>

        <div className="lg:col-span-7 xl:col-span-5">
          <div className="card-dark p-2">
            <MetadataEditorPane
              specKey={activeKey}
              spec={activeSpec}
              draft={activeDraft}
              onChange={(patch) => updatePlatformDraft(activeKey, patch)}
              validation={activeValidation}
              imageCount={imageCount}
              activeSlideIndex={activeSlideIndex}
              onSelectSlide={setActiveSlideIndex}
              onSeekToSeconds={handleSeekToSeconds}
            />
          </div>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:col-span-12 xl:col-span-3 xl:grid-cols-1">
          <QuickStatsCard target={pipelineTargets[activeKey]} validation={activeValidation} />
          <CompetitorLinksCard
            checks={latestResearchContext?.reference_checks ?? []}
            takeawayCount={latestResearchContext?.competitor_structural_takeaways?.length ?? 0}
          />
          <CompetitorChannelsCard channels={latestResearchContext?.competitor_channels ?? []} />
          <NextStepCard
            approved={pipelineStatus === 'approved'}
            platformCount={placementKeys.length}
            onContinue={() => setWorkspaceView('publish')}
          />
        </div>
      </div>

      {/* Sticky action bar */}
      {pipelineStatus === 'awaiting_approval' && (
        <div className="fixed inset-x-3 bottom-3 z-30 lg:left-[17rem] lg:right-6">
          <div className="mx-auto flex max-w-[1400px] flex-col gap-2.5 rounded-3xl border border-white bg-white/90 p-3 shadow-[0_24px_50px_-20px_rgba(40,20,120,0.45)] backdrop-blur-xl md:flex-row md:items-center">
            <div className="flex flex-1 items-center gap-2">
              <input
                type="text"
                value={feedbackInput}
                onChange={(e) => setFeedbackInput(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && void handleRegenerate()}
                disabled={isResuming}
                placeholder='Ask the AI for changes, e.g. "Make the hook punchier"'
                aria-label="Feedback for the AI"
                className="input-light py-2.5 text-sm"
              />
              <button
                type="button"
                onClick={() => void handleRegenerate()}
                disabled={isResuming || !feedbackInput.trim()}
                className="btn-ghost shrink-0"
              >
                {pendingAction === 'regenerate' ? (
                  <LoaderCircle size={15} className="animate-spin" />
                ) : (
                  <RotateCw size={15} />
                )}
                <span className="hidden sm:inline">Regenerate</span>
              </button>
            </div>
            <div className="flex items-center justify-between gap-3 md:justify-end">
              {!allPlacementsValid && (
                <span className="flex items-center gap-2 text-xs font-medium text-rose-600">
                  {invalidKeys.length === 1
                    ? `${placementDisplayName(invalidKeys[0], specs[invalidKeys[0]])} is over a platform limit`
                    : `${invalidKeys.length} platforms are over a limit`}
                  {canSkip(invalidKeys) && (
                    <button
                      type="button"
                      onClick={() => skipPlatforms(invalidKeys)}
                      aria-label={
                        invalidKeys.length === 1
                          ? `Skip ${placementDisplayName(invalidKeys[0], specs[invalidKeys[0]])}`
                          : `Skip ${invalidKeys.length} platforms`
                      }
                      className="rounded-full border border-rose-200 bg-white px-2.5 py-1 font-semibold text-rose-700 hover:bg-rose-50"
                    >
                      {invalidKeys.length === 1 ? 'Skip it' : 'Skip them'}
                    </button>
                  )}
                </span>
              )}
              <button
                type="button"
                onClick={() => void handleApprove()}
                disabled={isResuming || !allPlacementsValid}
                className="btn-primary shrink-0"
                title={
                  allPlacementsValid
                    ? 'Save the final copy and unlock publishing'
                    : 'Fix or skip the platforms that are over a limit first'
                }
              >
                {pendingAction === 'approve' ? (
                  <LoaderCircle size={16} className="animate-spin" />
                ) : (
                  <CheckCircle2 size={16} />
                )}
                {skippedKeys.length > 0
                  ? `Approve ${includedKeys.length} platform${includedKeys.length > 1 ? 's' : ''}`
                  : 'Approve all'}
              </button>
            </div>
          </div>
        </div>
      )}

      <ContextInspectorDrawer
        open={inspectorOpen}
        onClose={() => setInspectorOpen(false)}
        contentBrief={latestContentBrief}
        researchContext={latestResearchContext}
        researchTelemetry={latestResearchTelemetry}
      />
    </div>
  );
}

export default ApprovalStudio;
