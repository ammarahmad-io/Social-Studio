import { useEffect, useRef, useState } from 'react';
import { API_BASE, apiFetch } from '../lib/api';
import { useStudioStore } from '../store/useStudioStore';
import type {
  ContentBrief,
  PipelineStartResponse,
  PipelineStepKey,
  PipelineStepStatus,
  ResearchContext,
  ResearchTelemetry,
  SEOTargetResult,
} from '../types/media';

const STEP_META: { key: PipelineStepKey; num: number; label: string }[] = [
  { key: 'ingesting', num: 1, label: 'Media Ingestion' },
  { key: 'researching', num: 2, label: 'SEO Playbook' },
  { key: 'generating_seo', num: 3, label: 'SEO Strategist & Critic' },
  { key: 'human_approval', num: 4, label: 'Human Approval' },
];

function stepBadgeStyles(status: PipelineStepStatus): string {
  switch (status) {
    case 'completed':
      return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-200';
    case 'skipped':
      return 'border-sky-500/30 bg-sky-500/10 text-sky-200';
    case 'running':
      return 'border-indigo-500/50 bg-indigo-500/15 text-indigo-100';
    case 'awaiting':
      return 'border-amber-500/50 bg-amber-500/15 text-amber-200';
    case 'halted':
    case 'error':
      return 'border-rose-500/40 bg-rose-500/10 text-rose-200';
    default:
      return 'border-slate-800 bg-slate-950/60 text-slate-400';
  }
}

function stepIcon(status: PipelineStepStatus): string {
  switch (status) {
    case 'completed':
      return '✓';
    case 'skipped':
      return '↷';
    case 'running':
      return '●';
    case 'awaiting':
      return '⏸';
    case 'halted':
      return '⚠';
    case 'error':
      return '✕';
    default:
      return '○';
  }
}

export function PipelineRunnerPanel() {
  const {
    uploadedAssets,
    specs,
    postType,
    selectedPlacements,
    language,
    caption,
    competitorRefs,
    activePostId,
    activeThreadId,
    pipelineStatus,
    pipelineSteps,
    pipelineMessage,
    pipelineError,
    pipelineTargets,
    regenerationCount,
    isResuming,
    setActiveIngestion,
    setPipelineStatus,
    setPipelineMeta,
    resetPipelineSteps,
    updatePipelineStep,
    setLatestResearch,
    setPipelineTargets,
    setRestoredMediaAssets,
    setWorkspaceView,
    setActivePlacementTab,
    fetchRecentPosts,
    resumePipeline,
  } = useStudioStore();

  const [forceRefreshPlaybook, setForceRefreshPlaybook] = useState(false);
  const [feedbackInput, setFeedbackInput] = useState('');
  const [elapsedSec, setElapsedSec] = useState(0);
  const eventSourceRef = useRef<EventSource | null>(null);

  const confirmedAssets = uploadedAssets.filter((a) => a.upload_status === 'confirmed');
  const compatiblePlacements = selectedPlacements.filter((key) => {
    const spec = specs[key];
    return !spec || (spec.supported_post_types?.includes(postType) ?? true);
  });

  useEffect(() => {
    if (pipelineStatus !== 'running') return;
    setElapsedSec(0);
    const timer = window.setInterval(() => {
      setElapsedSec((prev) => +(prev + 0.1).toFixed(1));
    }, 100);
    return () => window.clearInterval(timer);
  }, [pipelineStatus]);

  useEffect(() => {
    return () => {
      eventSourceRef.current?.close();
      eventSourceRef.current = null;
    };
  }, []);

  if (confirmedAssets.length === 0 && !activePostId) {
    return null;
  }

  const pickAssetsForRun = () => {
    if (postType === 'image_carousel') {
      const imgs = confirmedAssets.filter((a) => a.mime_type.startsWith('image/'));
      return imgs.length > 0 ? imgs : confirmedAssets;
    }
    const vids = confirmedAssets.filter((a) => a.mime_type.startsWith('video/'));
    return vids.length > 0 ? [vids[0]] : [confirmedAssets[0]];
  };

  const handleRunFullPipeline = async () => {
    if (confirmedAssets.length === 0) {
      setPipelineMeta({ pipelineError: 'Upload at least one confirmed media asset first.' });
      return;
    }
    if (compatiblePlacements.length === 0) {
      setPipelineMeta({
        pipelineError: `Select at least one Target Placement compatible with '${postType}'.`,
      });
      return;
    }

    eventSourceRef.current?.close();
    eventSourceRef.current = null;
    resetPipelineSteps();
    setPipelineStatus('running');
    setPipelineMeta({ pipelineError: null, pipelineMessage: null, regenerationCount: 0 });
    updatePipelineStep('ingesting', { status: 'running', message: 'Queuing pipeline run…' });

    const runAssets = pickAssetsForRun();
    try {
      const startRes = await apiFetch<PipelineStartResponse>('/api/pipeline/start', {
        method: 'POST',
        body: JSON.stringify({
          asset_ids: runAssets.map((a) => a.asset_id),
          post_type: postType,
          target_placements: compatiblePlacements,
          language,
          user_instructions: caption.trim() || null,
          competitor_refs: competitorRefs,
          force_refresh_playbook: forceRefreshPlaybook,
          skip_ingestion: false,
        }),
      });

      setPipelineMeta({
        activePostId: startRes.post_id,
        activeThreadId: startRes.thread_id,
      });
      setRestoredMediaAssets(
        runAssets.map((a, idx) => ({
          id: a.asset_id,
          filename: a.original_filename,
          mime_type: a.mime_type,
          width: a.width,
          height: a.height,
          duration_sec: a.duration_sec,
          sort_order: idx,
          storage_provider: a.storage_provider,
          preview_url: `/api/uploads/media/${a.asset_id}`,
        })),
      );

      const es = new EventSource(`${API_BASE}/api/pipeline/${startRes.post_id}/stream`);
      eventSourceRef.current = es;

      es.addEventListener('progress', (evt) => {
        try {
          const data = JSON.parse((evt as MessageEvent).data) as {
            step?: string;
            status?: PipelineStepStatus;
            message?: string;
          };
          const stepKey = data.step as PipelineStepKey | undefined;
          if (
            stepKey &&
            (stepKey === 'ingesting' ||
              stepKey === 'researching' ||
              stepKey === 'generating_seo' ||
              stepKey === 'human_approval')
          ) {
            updatePipelineStep(stepKey, {
              status: data.status || 'running',
              message: data.message || '',
            });
          }
        } catch {
          /* ignore malformed frame */
        }
      });

      es.addEventListener('node_update', (evt) => {
        try {
          const data = JSON.parse((evt as MessageEvent).data) as {
            post_id?: string;
            node?: string;
            content_brief?: ContentBrief | null;
            research_context?: ResearchContext | null;
            telemetry?: ResearchTelemetry | null;
            targets?: Record<string, SEOTargetResult>;
            pipeline_halted?: boolean;
            user_action_required?: string | null;
          };
          if (data.node === 'ingest_node' && data.content_brief) {
            setActiveIngestion(data.post_id || startRes.post_id, data.content_brief);
            updatePipelineStep('ingesting', {
              status: 'completed',
              message: `Ingested (${data.content_brief.niche_category || 'ready'})`,
            });
          } else if (data.node === 'research_node' && data.research_context) {
            setLatestResearch(data.research_context, data.telemetry ?? null);
            updatePipelineStep('researching', {
              status: 'completed',
              message: data.telemetry?.cache_hit
                ? '7-day cache hit (0 credits)'
                : `Playbook ready (${data.telemetry?.search_provider_used || 'live'})`,
            });
          } else if (data.node === 'strategy_node' && data.targets) {
            setPipelineTargets(data.targets);
            updatePipelineStep('generating_seo', {
              status: 'completed',
              message: `${Object.keys(data.targets).length} platform package(s) drafted`,
            });
          }
        } catch {
          /* ignore malformed frame */
        }
      });

      es.addEventListener('interrupt', (evt) => {
        try {
          const data = JSON.parse((evt as MessageEvent).data) as {
            post_id?: string;
            thread_id?: string;
            interrupt_payload?: {
              targets?: Record<string, SEOTargetResult>;
              content_brief?: ContentBrief | null;
              research_context?: ResearchContext | null;
              regeneration_count?: number;
            };
          };
          const payload = data.interrupt_payload;
          if (payload?.content_brief) {
            setActiveIngestion(data.post_id || startRes.post_id, payload.content_brief);
          }
          if (payload?.research_context) {
            setLatestResearch(payload.research_context);
          }
          if (payload?.targets) {
            setPipelineTargets(payload.targets);
          }
          updatePipelineStep('human_approval', {
            status: 'awaiting',
            message: 'Paused at LangGraph checkpoint — review & approve below',
          });
          setPipelineMeta({
            activeThreadId: data.thread_id || startRes.thread_id,
            regenerationCount: payload?.regeneration_count ?? 0,
          });
          setPipelineStatus('awaiting_approval');
          setWorkspaceView('approval');
          void fetchRecentPosts();
        } finally {
          es.close();
          eventSourceRef.current = null;
        }
      });

      es.addEventListener('complete', (evt) => {
        try {
          const data = JSON.parse((evt as MessageEvent).data) as {
            final_status?: string;
            pipeline_halted?: boolean;
            user_action_required?: string | null;
          };
          if (data.pipeline_halted || data.final_status === 'needs_user_note') {
            setPipelineStatus('halted');
            setPipelineMeta({
              pipelineMessage:
                data.user_action_required ||
                'Pipeline halted: add a brief note in Your Thoughts and re-run.',
            });
            updatePipelineStep('ingesting', {
              status: 'halted',
              message: data.user_action_required || 'Needs creator note',
            });
          } else if (data.final_status === 'approved') {
            setPipelineStatus('approved');
          } else {
            setPipelineStatus('idle');
          }
          void fetchRecentPosts();
        } finally {
          es.close();
          eventSourceRef.current = null;
        }
      });

      es.addEventListener('error', (evt) => {
        const msgEvt = evt as MessageEvent;
        let errText = 'Pipeline stream disconnected unexpectedly.';
        if (typeof msgEvt.data === 'string' && msgEvt.data) {
          try {
            const parsed = JSON.parse(msgEvt.data) as { message?: string };
            if (parsed.message) errText = parsed.message;
          } catch {
            errText = msgEvt.data;
          }
        }
        setPipelineStatus('error');
        setPipelineMeta({ pipelineError: errText });
        es.close();
        eventSourceRef.current = null;
      });
    } catch (err) {
      setPipelineStatus('error');
      setPipelineMeta({
        pipelineError: err instanceof Error ? err.message : 'Failed to start pipeline.',
      });
    }
  };

  const handleRegenerate = async () => {
    const trimmed = feedbackInput.trim();
    const ok = await resumePipeline('regenerate', trimmed);
    if (ok) {
      setFeedbackInput('');
    }
  };

  const targetList = Object.values(pipelineTargets);
  const isRunning = pipelineStatus === 'running';

  return (
    <section className="space-y-4 rounded-xl border border-indigo-500/40 bg-gradient-to-br from-slate-900/90 via-slate-900/80 to-indigo-950/30 p-6 shadow-xl">
      {/* Header & Launch Control */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-semibold text-white">
              Stage 4 — Unified AI Pipeline &amp; Durable Approval Gate
            </h2>
            <span className="rounded-full bg-indigo-500/20 px-2.5 py-0.5 text-[11px] font-medium text-indigo-300 ring-1 ring-indigo-500/40">
              Neon PostgresSaver + SSE
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            One-click end-to-end execution with live progress streaming and server-restart-safe HITL pause.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 self-start sm:self-auto">
          <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200">
            <input
              type="checkbox"
              checked={forceRefreshPlaybook}
              onChange={(e) => setForceRefreshPlaybook(e.target.checked)}
              disabled={isRunning}
              className="rounded border-slate-700 bg-slate-950 text-indigo-500 focus:ring-indigo-500"
            />
            <span>Force refresh playbook</span>
          </label>

          <button
            type="button"
            onClick={() => void handleRunFullPipeline()}
            disabled={isRunning || isResuming || confirmedAssets.length === 0}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-md transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isRunning ? (
              <>
                <span className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-white border-t-transparent" />
                <span>Running Pipeline… ({elapsedSec.toFixed(1)}s)</span>
              </>
            ) : (
              <span>Run Full AI Pipeline</span>
            )}
          </button>
        </div>
      </div>

      {/* 4-Step Live Progress Stepper */}
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
        {STEP_META.map((step) => {
          const st = pipelineSteps[step.key];
          return (
            <div
              key={step.key}
              className={`rounded-lg border p-3 transition ${stepBadgeStyles(st.status)}`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wide">
                  {step.num}. {step.label}
                </span>
                <span
                  className={`text-xs ${st.status === 'running' ? 'animate-pulse' : ''}`}
                  aria-hidden
                >
                  {stepIcon(st.status)}
                </span>
              </div>
              <p className="mt-1 line-clamp-2 text-[11px] opacity-85" title={st.message}>
                {st.message}
              </p>
            </div>
          );
        })}
      </div>

      {/* Error or Halt Notices */}
      {pipelineError && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
          {pipelineError}
        </div>
      )}

      {pipelineStatus === 'halted' && pipelineMessage && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs text-amber-200">
          <strong className="font-semibold">Action Required: </strong>
          {pipelineMessage}
        </div>
      )}

      {/* HITL Approval Gate Bar */}
      {pipelineStatus === 'awaiting_approval' && (
        <div className="space-y-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-semibold text-amber-200">
                  Human-in-the-Loop Approval Gate
                </span>
                {activeThreadId && (
                  <span
                    className="rounded-md border border-amber-500/30 bg-slate-950/70 px-2 py-0.5 font-mono text-[11px] text-amber-300"
                    title="Checkpoint persisted in Neon PostgresSaver — survives browser reloads & backend restarts"
                  >
                    Paused at LangGraph checkpoint ({activeThreadId})
                  </span>
                )}
                {regenerationCount > 0 && (
                  <span className="rounded-full bg-indigo-500/20 px-2 py-0.5 text-[11px] text-indigo-200">
                    Revision #{regenerationCount}
                  </span>
                )}
              </div>
              <p className="mt-1 text-xs text-amber-100/80">
                Inspect or tweak any platform copy in the editor below, then approve to persist final copy or request AI revisions.
              </p>
            </div>

            <button
              type="button"
              onClick={() => setWorkspaceView('approval')}
              className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg border border-indigo-400/50 bg-indigo-500/20 px-3 py-2 text-xs font-semibold text-indigo-100 transition hover:bg-indigo-500/30 sm:self-auto"
            >
              Open Approval Studio →
            </button>

            <button
              type="button"
              onClick={() => void resumePipeline('approve')}
              disabled={isResuming}
              className="inline-flex shrink-0 items-center gap-2 self-start rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow transition hover:bg-emerald-500 disabled:cursor-wait disabled:opacity-60 sm:self-auto"
            >
              {isResuming ? 'Saving…' : '✓ Approve & Save Final Copy'}
            </button>
          </div>

          {/* Per-Target SEO Score Quick-Jump Pills */}
          {targetList.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {targetList.map((t) => (
                <button
                  key={t.spec_key}
                  type="button"
                  onClick={() => setActivePlacementTab(t.spec_key)}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-800 bg-slate-950/80 px-2.5 py-1 text-[11px] text-slate-200 hover:border-indigo-400"
                >
                  <span>{t.label}</span>
                  <span
                    className={`font-semibold ${
                      t.seo_score >= 85 ? 'text-emerald-300' : 'text-amber-300'
                    }`}
                  >
                    {t.seo_score}/100
                  </span>
                </button>
              ))}
            </div>
          )}

          {/* Request AI Revisions Row */}
          <div className="flex flex-col gap-2 pt-1 sm:flex-row">
            <input
              type="text"
              value={feedbackInput}
              onChange={(e) => setFeedbackInput(e.target.value)}
              disabled={isResuming}
              placeholder='Request AI Revisions (e.g., "Make the hook punchier and remove #AITutorial")'
              className="flex-1 rounded-lg border border-amber-500/30 bg-slate-950/90 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-amber-400 focus:outline-none"
            />
            <button
              type="button"
              onClick={() => void handleRegenerate()}
              disabled={isResuming || !feedbackInput.trim()}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-500/20 px-4 py-2 text-xs font-semibold text-amber-100 transition hover:bg-amber-500/30 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isResuming ? 'Regenerating…' : '↻ Regenerate'}
            </button>
          </div>
        </div>
      )}

      {/* Approved Banner */}
      {pipelineStatus === 'approved' && (
        <div className="flex flex-col gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/15 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-sm font-semibold text-emerald-200">
              ✓ Approved &amp; Ready for Stage 6 Publishing
            </p>
            <p className="mt-0.5 text-xs text-emerald-100/80">
              All edited platform titles, captions, and hashtags have been saved to Neon PostTargets.
            </p>
          </div>
          {activeThreadId && (
            <span className="rounded-md border border-emerald-500/30 bg-slate-950/60 px-2.5 py-1 font-mono text-[11px] text-emerald-300">
              {activeThreadId}
            </span>
          )}
        </div>
      )}
    </section>
  );
}

export default PipelineRunnerPanel;
