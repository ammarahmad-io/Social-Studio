import { useCallback, useEffect, useRef } from 'react';
import { API_BASE, apiFetch, withAuthQuery } from '../lib/api';
import { failRunningSteps } from '../lib/pipelineErrors';
import { getCompatiblePlacements } from '../lib/pipelineReadiness';
import { runCompetitorIds, useCompetitorsStore } from '../store/useCompetitorsStore';
import { useStudioStore } from '../store/useStudioStore';
import type {
  ContentBrief,
  MediaAssetItem,
  PipelineStartResponse,
  PipelineStepKey,
  PipelineStepStatus,
  ResearchContext,
  ResearchTelemetry,
  SEOTargetResult,
} from '../types/media';
import type { PostType } from '../types/specs';

const STEP_KEYS: PipelineStepKey[] = ['ingesting', 'researching', 'generating_seo', 'human_approval'];

function pickAssetsForRun(postType: PostType, confirmed: MediaAssetItem[]): MediaAssetItem[] {
  if (postType === 'image_carousel') {
    const imgs = confirmed.filter((a) => a.mime_type.startsWith('image/'));
    return imgs.length > 0 ? imgs : confirmed;
  }
  const vids = confirmed.filter((a) => a.mime_type.startsWith('video/'));
  return vids.length > 0 ? [vids[0]] : [confirmed[0]];
}

const finish = () => useStudioStore.getState().setPipelineMeta({ pipelineFinishedAt: Date.now() });

/**
 * Starts the unified LangGraph pipeline and listens to its SSE stream.
 * Lives at the App level so switching between Composer and Approval Studio
 * never closes an in-flight stream.
 */
export function usePipelineRun() {
  const eventSourceRef = useRef<EventSource | null>(null);

  useEffect(() => {
    return () => {
      eventSourceRef.current?.close();
      eventSourceRef.current = null;
    };
  }, []);

  const listen = useCallback((postId: string, threadId: string | null) => {
    const es = new EventSource(withAuthQuery(`${API_BASE}/api/pipeline/${postId}/stream`));
    eventSourceRef.current = es;
    const closeStream = () => {
      es.close();
      if (eventSourceRef.current === es) eventSourceRef.current = null;
    };

    es.addEventListener('progress', (evt) => {
      try {
        const data = JSON.parse((evt as MessageEvent).data) as {
          step?: string;
          status?: PipelineStepStatus;
          message?: string;
        };
        const stepKey = data.step as PipelineStepKey | undefined;
        if (stepKey && STEP_KEYS.includes(stepKey)) {
          useStudioStore.getState().updatePipelineStep(stepKey, {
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
        };
        const st = useStudioStore.getState();
        if (data.node === 'ingest_node' && data.content_brief) {
          st.setActiveIngestion(data.post_id || postId, data.content_brief);
          st.updatePipelineStep('ingesting', {
            status: 'completed',
            message: `Understood your content (${data.content_brief.niche_category || 'ready'})`,
          });
        } else if (data.node === 'research_node' && data.research_context) {
          st.setLatestResearch(data.research_context, data.telemetry ?? null);
          st.updatePipelineStep('researching', {
            status: 'completed',
            message: data.telemetry?.cache_hit
              ? 'Reused this week’s research (0 credits)'
              : `Fresh research ready (${data.telemetry?.search_provider_used || 'live'})`,
          });
        } else if (data.node === 'strategy_node' && data.targets) {
          st.setPipelineTargets(data.targets);
          st.updatePipelineStep('generating_seo', {
            status: 'completed',
            message: `${Object.keys(data.targets).length} platform package(s) written & scored`,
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
        const st = useStudioStore.getState();
        const payload = data.interrupt_payload;
        if (payload?.content_brief) {
          st.setActiveIngestion(data.post_id || postId, payload.content_brief);
        }
        if (payload?.research_context) st.setLatestResearch(payload.research_context);
        if (payload?.targets) st.setPipelineTargets(payload.targets);
        st.updatePipelineStep('human_approval', {
          status: 'awaiting',
          message: 'Ready for your review',
        });
        st.setPipelineMeta({
          activeThreadId: data.thread_id || threadId,
          regenerationCount: payload?.regeneration_count ?? 0,
        });
        st.setPipelineStatus('awaiting_approval');
        st.setWorkspaceView('approval');
        void st.fetchRecentPosts();
      } finally {
        finish();
        closeStream();
      }
    });

    es.addEventListener('complete', (evt) => {
      try {
        const data = JSON.parse((evt as MessageEvent).data) as {
          final_status?: string;
          pipeline_halted?: boolean;
          user_action_required?: string | null;
        };
        const st = useStudioStore.getState();
        if (data.pipeline_halted || data.final_status === 'needs_user_note') {
          st.setPipelineStatus('halted');
          st.setPipelineMeta({
            pipelineMessage:
              data.user_action_required ||
              'The AI needs a little more context. Add a note for the AI and run again.',
          });
          st.updatePipelineStep('ingesting', {
            status: 'halted',
            message: data.user_action_required || 'Needs a note from you',
          });
        } else if (data.final_status === 'approved') {
          st.setPipelineStatus('approved');
        } else {
          st.setPipelineStatus('idle');
        }
        void st.fetchRecentPosts();
      } finally {
        finish();
        closeStream();
      }
    });

    es.addEventListener('error', (evt) => {
      const msgEvt = evt as MessageEvent;
      let errText = 'Lost connection to the pipeline stream.';
      if (typeof msgEvt.data === 'string' && msgEvt.data) {
        try {
          const parsed = JSON.parse(msgEvt.data) as { message?: string };
          if (parsed.message) errText = parsed.message;
        } catch {
          errText = msgEvt.data;
        }
      }
      const st = useStudioStore.getState();
      useStudioStore.setState({ pipelineSteps: failRunningSteps(st.pipelineSteps) });
      st.setPipelineStatus('error');
      st.setPipelineMeta({ pipelineError: errText, canContinue: true });
      finish();
      closeStream();
    });
  }, []);

  /** Pick up a failed job at the step that failed. Finished steps are saved on the server. */
  const continueRun = useCallback(() => {
    const st = useStudioStore.getState();
    if (!st.activePostId) return;
    const step = STEP_KEYS.find((key) => !['completed', 'skipped'].includes(st.pipelineSteps[key].status));
    if (step) st.updatePipelineStep(step, { status: 'running', message: 'Continuing…' });
    st.setPipelineStatus('running');
    st.setPipelineMeta({
      pipelineError: null,
      canContinue: false,
      pipelineStartedAt: Date.now(),
      pipelineFinishedAt: null,
    });
    listen(st.activePostId, st.activeThreadId);
  }, [listen]);

  const runPipeline = useCallback(async (forceRefreshPlaybook: boolean) => {
    const store = useStudioStore.getState();
    const {
      uploadedAssets,
      specs,
      postType,
      selectedPlacements,
      language,
      caption,
      competitorRefs,
    } = store;

    const confirmedAssets = uploadedAssets.filter((a) => a.upload_status === 'confirmed');
    const competitorsState = useCompetitorsStore.getState();
    // Saved channels the creator kept ticked in the composer (empty list = learn from none).
    const competitorChannelIds = competitorsState.loaded
      ? runCompetitorIds(competitorsState.competitors, competitorsState.excludedForRun, competitorsState.max_per_run)
      : null;
    const compatiblePlacements = getCompatiblePlacements(selectedPlacements, specs, postType);

    if (confirmedAssets.length === 0) {
      store.setPipelineMeta({ pipelineError: 'Upload at least one video or image first.' });
      return;
    }
    if (compatiblePlacements.length === 0) {
      store.setPipelineMeta({
        pipelineError: 'Select at least one platform that supports this post type.',
      });
      return;
    }

    eventSourceRef.current?.close();
    eventSourceRef.current = null;
    store.resetPipelineSteps();
    store.setPipelineStatus('running');
    store.setLatestResearch(null, null);
    store.setPipelineMeta({
      pipelineError: null,
      pipelineMessage: null,
      regenerationCount: 0,
      pipelineStartedAt: Date.now(),
      pipelineFinishedAt: null,
    });
    store.setActiveIngestion(null, null);
    store.updatePipelineStep('ingesting', { status: 'running', message: 'Queuing pipeline run…' });

    const runAssets = pickAssetsForRun(postType, confirmedAssets);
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
          competitor_channel_ids: competitorChannelIds,
          force_refresh_playbook: forceRefreshPlaybook,
          skip_ingestion: false,
        }),
      });

      const s = useStudioStore.getState();
      s.setPipelineMeta({
        activePostId: startRes.post_id,
        activeThreadId: startRes.thread_id,
        skippedPlacements: startRes.skipped_placements ?? [],
      });
      // The run only covers platforms the media fits; keep the selection in sync with it.
      if (startRes.target_placements && startRes.target_placements.length > 0) {
        useStudioStore.setState({ selectedPlacements: startRes.target_placements });
      }
      void s.fetchRecentPosts(); // the new job appears in Recent Jobs immediately ("Queued")
      s.setRestoredMediaAssets(
        runAssets.map((a, idx) => ({
          id: a.asset_id,
          filename: a.original_filename,
          mime_type: a.mime_type,
          width: a.width,
          height: a.height,
          duration_sec: a.duration_sec,
          sort_order: idx,
          storage_provider: a.storage_provider,
          preview_url: withAuthQuery(`/api/uploads/media/${a.asset_id}`),
        })),
      );

      listen(startRes.post_id, startRes.thread_id);
    } catch (err) {
      const st = useStudioStore.getState();
      useStudioStore.setState({ pipelineSteps: failRunningSteps(st.pipelineSteps) });
      st.setPipelineStatus('error');
      st.setPipelineMeta({
        pipelineError: err instanceof Error ? err.message : 'Failed to start pipeline.',
      });
      finish();
    }
  }, [listen]);

  return { runPipeline, continueRun };
}

export default usePipelineRun;
