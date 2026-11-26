import { useMemo, useRef, useState } from 'react';
import { validateTargetDraft } from '../../lib/platformLimits';
import { createEmptyDraft, useStudioStore } from '../../store/useStudioStore';
import type { EditableTargetDraft, PipelineMediaAsset } from '../../types/media';
import { ContextInspectorDrawer } from './ContextInspectorDrawer';
import { MetadataEditorPane } from './MetadataEditorPane';
import { PlatformPreviewPane } from './PlatformPreviewPane';
import { PublishPanel } from './PublishPanel';

function formatCopyPackage(label: string, draft: EditableTargetDraft): string {
  const sections: string[] = [`=== ${label} ===`];
  if (draft.title.trim()) sections.push(`TITLE:\n${draft.title.trim()}`);
  if (draft.caption.trim()) sections.push(`DESCRIPTION / CAPTION:\n${draft.caption.trim()}`);
  if (draft.chapters.length > 0) {
    sections.push(
      `CHAPTERS:\n${draft.chapters.map((c) => `${c.timestamp} ${c.title}`).join('\n')}`,
    );
  }
  if (draft.hashtags.length > 0) {
    sections.push(`HASHTAGS:\n${draft.hashtags.join(' ')}`);
  }
  if (draft.youtube_tags.length > 0) {
    sections.push(`YOUTUBE KEYWORD TAGS:\n${draft.youtube_tags.join(', ')}`);
  }
  if (draft.pinned_comment.trim()) {
    sections.push(`PINNED / FIRST COMMENT:\n${draft.pinned_comment.trim()}`);
  }
  if (draft.thumbnail_text.trim()) {
    sections.push(`THUMBNAIL / COVER TEXT:\n${draft.thumbnail_text.trim()}`);
  }
  return sections.join('\n\n');
}

interface ApprovalStudioProps {
  onOpenAccounts: () => void;
}

export function ApprovalStudio({ onOpenAccounts }: ApprovalStudioProps) {
  const {
    specs,
    selectedPlacements,
    activePlacementTab,
    platformDrafts,
    pipelineTargets,
    pipelineStatus,
    pipelineError,
    activeThreadId,
    regenerationCount,
    isResuming,
    latestContentBrief,
    latestResearchContext,
    latestResearchTelemetry,
    restoredMediaAssets,
    uploadedAssets,
    setActivePlacementTab,
    updatePlatformDraft,
    resumePipeline,
    setWorkspaceView,
  } = useStudioStore();

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [activeSlideIndex, setActiveSlideIndex] = useState(0);
  const [feedbackInput, setFeedbackInput] = useState('');
  const [copiedToast, setCopiedToast] = useState(false);

  // Merge restored media assets (after reload/restart) or newly uploaded assets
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
    if (targetKeys.length > 0) return targetKeys;
    return selectedPlacements;
  }, [pipelineTargets, selectedPlacements]);

  const activeKey = placementKeys.includes(activePlacementTab)
    ? activePlacementTab
    : placementKeys[0] ?? '';
  const activeSpec = activeKey ? specs[activeKey] : undefined;
  const activeDraft: EditableTargetDraft =
    (activeKey && platformDrafts[activeKey]) || createEmptyDraft();

  // Compute live validation across ALL active placements so Approve is safely gated
  const validationsByKey = useMemo(() => {
    const map: Record<string, ReturnType<typeof validateTargetDraft>> = {};
    for (const key of placementKeys) {
      const d = platformDrafts[key] || createEmptyDraft();
      map[key] = validateTargetDraft(key, d, specs[key], videoDurationSec);
    }
    return map;
  }, [placementKeys, platformDrafts, specs, videoDurationSec]);

  const activeValidation = activeKey
    ? validationsByKey[activeKey]
    : { ok: true, errors: [], warnings: [] };
  const allPlacementsValid = placementKeys.every((k) => validationsByKey[k]?.ok ?? true);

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
    const text = formatCopyPackage(activeSpec?.label || activeKey, activeDraft);
    try {
      await navigator.clipboard.writeText(text);
      setCopiedToast(true);
      window.setTimeout(() => setCopiedToast(false), 2000);
    } catch {
      /* ignore */
    }
  };

  const handleRegenerate = async () => {
    const trimmed = feedbackInput.trim();
    if (!trimmed) return;
    const ok = await resumePipeline('regenerate', trimmed);
    if (ok) {
      setFeedbackInput('');
    }
  };

  if (placementKeys.length === 0) {
    return (
      <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-8 text-center">
        <p className="text-sm font-medium text-slate-300">
          No generated platform targets yet.
        </p>
        <p className="mt-1 text-xs text-slate-500">
          Run the AI Pipeline in Composer or restore a post from Recent Jobs to open Approval Studio.
        </p>
        <button
          type="button"
          onClick={() => setWorkspaceView('composer')}
          className="mt-4 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
        >
          ← Back to Composer
        </button>
      </section>
    );
  }

  return (
    <div className="space-y-5">
      {/* Top Studio Bar */}
      <div className="flex flex-col gap-3 rounded-xl border border-slate-800 bg-slate-900/80 p-4 shadow-lg xl:flex-row xl:items-center xl:justify-between">
        {/* Placement Switcher Pills */}
        <div className="flex flex-wrap items-center gap-2">
          {placementKeys.map((key) => {
            const spec = specs[key];
            const target = pipelineTargets[key];
            const val = validationsByKey[key];
            const isActive = key === activeKey;
            const dotColor = !val?.ok
              ? 'bg-rose-400'
              : val.warnings.length > 0
                ? 'bg-amber-400'
                : 'bg-emerald-400';

            return (
              <button
                key={key}
                type="button"
                onClick={() => setActivePlacementTab(key)}
                className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                  isActive
                    ? 'border-indigo-500 bg-indigo-600 text-white shadow'
                    : 'border-slate-800 bg-slate-950 text-slate-300 hover:border-slate-700'
                }`}
              >
                <span className={`h-2 w-2 rounded-full ${dotColor}`} />
                <span>{spec?.label || target?.label || key}</span>
                {target && (
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                      isActive
                        ? 'bg-indigo-800/80 text-indigo-100'
                        : 'bg-slate-900 text-slate-300'
                    }`}
                  >
                    {target.seo_score}/100
                  </span>
                )}
              </button>
            );
          })}
        </div>

        {/* Status & Utility Actions */}
        <div className="flex flex-wrap items-center gap-2">
          {pipelineStatus === 'awaiting_approval' && (
            <span className="rounded-full bg-amber-500/15 px-2.5 py-1 text-[11px] font-semibold text-amber-200 ring-1 ring-amber-500/40">
              ⏸ Awaiting Approval · Neon Checkpoint
            </span>
          )}
          {pipelineStatus === 'approved' && (
            <span className="rounded-full bg-emerald-500/15 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 ring-1 ring-emerald-500/40">
              ✓ Approved · Ready for Stage 6
            </span>
          )}
          {activeThreadId && (
            <span
              className="hidden rounded-md border border-slate-800 bg-slate-950 px-2 py-1 font-mono text-[10px] text-slate-400 sm:inline-block"
              title={`LangGraph thread_id: ${activeThreadId}`}
            >
              {activeThreadId}
            </span>
          )}

          <button
            type="button"
            onClick={() => setInspectorOpen(true)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-sky-500 hover:text-white"
          >
            📋 Brief &amp; Playbook
          </button>

          <button
            type="button"
            onClick={() => void handleCopyPackage()}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-emerald-500 hover:text-white"
          >
            {copiedToast ? '✓ Copied!' : '⎘ Copy Package'}
          </button>
        </div>
      </div>

      {pipelineError && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
          {pipelineError}
        </div>
      )}

      {/* Split-Screen Studio Grid (Left 5 cols sticky preview / Right 7 cols editor + HITL bar) */}
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
        <div className="lg:sticky lg:top-6 lg:col-span-5">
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

        <div className="space-y-4 lg:col-span-7">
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

          {/* Sticky Bottom HITL Approval Bar */}
          {pipelineStatus === 'awaiting_approval' && (
            <div className="sticky bottom-4 z-20 space-y-3 rounded-xl border border-amber-500/40 bg-slate-950/95 p-4 shadow-2xl backdrop-blur">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div className="text-xs">
                  <span className="font-semibold text-amber-200">
                    Ready to lock in final copy?
                  </span>
                  {regenerationCount > 0 && (
                    <span className="ml-2 rounded-full bg-indigo-500/20 px-2 py-0.5 text-[10px] text-indigo-200">
                      Revision #{regenerationCount}
                    </span>
                  )}
                  <p className="mt-0.5 text-[11px] text-slate-400">
                    Saves all edited titles, descriptions, hashtags, YouTube tags, chapters, and alt-texts to Neon.
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => void resumePipeline('approve')}
                  disabled={isResuming || !allPlacementsValid}
                  title={
                    !allPlacementsValid
                      ? 'Fix hard platform limit errors before approving'
                      : 'Approve and save final copy to Neon'
                  }
                  className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {isResuming ? 'Saving…' : '✓ Approve & Save Final Copy'}
                </button>
              </div>

              <div className="flex flex-col gap-2 sm:flex-row">
                <input
                  type="text"
                  value={feedbackInput}
                  onChange={(e) => setFeedbackInput(e.target.value)}
                  disabled={isResuming}
                  placeholder='Request AI Revisions (e.g., "Shorten YouTube title under 60 chars and sharpen hook")'
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-amber-400 focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => void handleRegenerate()}
                  disabled={isResuming || !feedbackInput.trim()}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/20 px-4 py-2 text-xs font-semibold text-amber-100 transition hover:bg-amber-500/30 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {isResuming ? 'Regenerating…' : '↻ Regenerate'}
                </button>
              </div>
            </div>
          )}

          {pipelineStatus === 'approved' && (
            <div className="space-y-4">
              <div className="flex flex-col gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/15 p-4 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="text-sm font-semibold text-emerald-200">
                    ✓ Approved &amp; Saved to Neon
                  </p>
                  <p className="text-xs text-emerald-100/80">
                    Final per-platform copy, split hashtags, and YouTube keyword tags are locked in and ready to publish.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleCopyPackage()}
                  className="self-start rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 sm:self-auto"
                >
                  {copiedToast ? '✓ Copied!' : 'Copy Final Package'}
                </button>
              </div>

              <PublishPanel
                placementKeys={placementKeys}
                onOpenAccounts={onOpenAccounts}
              />
            </div>
          )}
        </div>
      </div>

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
