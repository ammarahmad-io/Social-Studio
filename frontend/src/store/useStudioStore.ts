import { create } from 'zustand';
import { apiFetch, withAuthQuery } from '../lib/api';
import { MAX_COMPETITOR_REFS } from '../lib/competitorRefs';
import type { PlatformSpecsMap, PostType } from '../types/specs';
import type {
  AccountsListResponse,
  ContentBrief,
  EditableTargetDraft,
  MediaAssetItem,
  PipelineMediaAsset,
  PipelineResumeResponse,
  PipelineStateResponse,
  PipelineStatus,
  PipelineStepKey,
  PipelineStepState,
  PublishPostResponse,
  PublishTargetResult,
  PublishVisibility,
  RecentPipelinePost,
  ResearchContext,
  ResearchTelemetry,
  SearchSettings,
  SearchStatus,
  SearchSettingsUpdate,
  SEOTargetResult,
  SkippedPlacement,
  SocialAccountSummary,
  StorageSettings,
  StorageSettingsUpdate,
  TestR2Payload,
  TestR2Result,
  TestSearchPayload,
  TestSearchResult,
} from '../types/media';

export type ContentLanguage = 'auto' | 'english' | 'hinglish';
export type WorkspaceView =
  | 'composer'
  | 'approval'
  | 'publish'
  | 'jobs'
  | 'accounts'
  | 'competitors'
  | 'storage'
  | 'search';
export type PlatformDraft = EditableTargetDraft;

const VALID_POST_TYPES: PostType[] = ['long_video', 'short_video', 'image_carousel'];

export function createEmptyDraft(): EditableTargetDraft {
  return {
    title: '',
    caption: '',
    hashtags: [],
    youtube_tags: [],
    pinned_comment: '',
    thumbnail_text: '',
    chapters: [],
    alt_texts: [],
  };
}

export function createInitialPipelineSteps(): Record<PipelineStepKey, PipelineStepState> {
  return {
    ingesting: { status: 'pending', message: 'Waiting to start' },
    researching: { status: 'pending', message: '7-day SEO Playbook cache' },
    generating_seo: { status: 'pending', message: 'Strategist + Hybrid Critic' },
    human_approval: { status: 'pending', message: 'LangGraph interrupt() gate' },
  };
}

function normalizeHashtagArray(raw: string[] | string | undefined): string[] {
  if (Array.isArray(raw)) {
    return raw
      .map((t) => String(t).trim().replace(/\s+/g, ''))
      .filter(Boolean)
      .map((t) => (t.startsWith('#') ? t : `#${t}`));
  }
  if (typeof raw === 'string') {
    return raw
      .replace(/,/g, ' ')
      .split(/\s+/)
      .map((t) => t.trim())
      .filter(Boolean)
      .map((t) => (t.startsWith('#') ? t : `#${t}`));
  }
  return [];
}

export function targetToDraft(target: SEOTargetResult): EditableTargetDraft {
  const ef = target.editor_fields;
  const meta = (target.generated_metadata || {}) as Record<string, unknown>;
  const rawYtTags =
    ef?.youtube_tags ??
    (Array.isArray(meta.youtube_tags)
      ? (meta.youtube_tags as string[])
      : Array.isArray(meta.tags)
        ? (meta.tags as string[])
        : []);

  return {
    title: ef?.title || (typeof meta.title === 'string' ? meta.title : ''),
    caption:
      ef?.caption ||
      (typeof meta.description === 'string'
        ? meta.description
        : typeof meta.caption === 'string'
          ? meta.caption
          : ''),
    hashtags: normalizeHashtagArray(ef?.hashtags),
    youtube_tags: rawYtTags.map((t) => String(t).replace(/^#+/, '').trim()).filter(Boolean),
    pinned_comment:
      ef?.pinned_comment ||
      (typeof meta.pinned_comment === 'string'
        ? meta.pinned_comment
        : typeof meta.first_comment === 'string'
          ? meta.first_comment
          : ''),
    thumbnail_text:
      ef?.thumbnail_text ||
      (typeof meta.thumbnail_text === 'string'
        ? meta.thumbnail_text
        : typeof meta.cover_text_idea === 'string'
          ? meta.cover_text_idea
          : ''),
    chapters: Array.isArray(ef?.chapters) ? ef.chapters : [],
    alt_texts: Array.isArray(ef?.alt_texts) ? ef.alt_texts : [],
  };
}

function skippedTargetKeys(targets: Record<string, SEOTargetResult> | undefined | null): string[] {
  return Object.entries(targets || {})
    .filter(([, t]) => t.publish_status === 'skipped')
    .map(([key]) => key);
}

/** Drop platforms the creator skipped at approval; they are no longer part of the post. */
function withoutSkipped(
  targets: Record<string, SEOTargetResult> | undefined | null,
): Record<string, SEOTargetResult> {
  return Object.fromEntries(Object.entries(targets || {}).filter(([, t]) => t.publish_status !== 'skipped'));
}

function targetsToDrafts(
  targets: Record<string, SEOTargetResult> | undefined | null,
): Record<string, EditableTargetDraft> {
  const drafts: Record<string, EditableTargetDraft> = {};
  if (!targets) return drafts;
  for (const [specKey, target] of Object.entries(targets)) {
    drafts[specKey] = targetToDraft(target);
  }
  return drafts;
}

interface StudioState {
  // Workspace view
  workspaceView: WorkspaceView;
  setWorkspaceView: (view: WorkspaceView) => void;

  // Platform specs / composer
  specs: PlatformSpecsMap;
  postType: PostType;
  selectedPlacements: string[];
  activePlacementTab: string;
  caption: string; // User thoughts / instructions for AI workflow
  language: ContentLanguage;
  competitorRefs: string[];
  platformDrafts: Record<string, EditableTargetDraft>;
  loadingSpecs: boolean;
  error: string | null;
  setPostType: (postType: PostType) => void;
  setCaption: (caption: string) => void;
  setLanguage: (language: ContentLanguage) => void;
  addCompetitorRef: (url: string) => void;
  removeCompetitorRef: (url: string) => void;
  setActivePlacementTab: (specKey: string) => void;
  updatePlatformDraft: (specKey: string, patch: Partial<EditableTargetDraft>) => void;
  applyGeneratedDrafts: (draftsBySpec: Record<string, EditableTargetDraft>) => void;
  togglePlacement: (specKey: string) => void;
  fetchSpecs: () => Promise<void>;

  // Storage settings
  storageSettings: StorageSettings | null;
  storageLoading: boolean;
  storageError: string | null;
  storageNotice: string | null;
  fetchStorageSettings: () => Promise<void>;
  saveStorageSettings: (update: StorageSettingsUpdate) => Promise<boolean>;
  testR2Connection: (payload?: TestR2Payload) => Promise<TestR2Result>;
  setStorageNotice: (notice: string | null) => void;

  // Search settings (Stage 3A)
  searchSettings: SearchSettings | null;
  searchLoading: boolean;
  searchError: string | null;
  fetchSearchSettings: () => Promise<void>;
  searchStatus: SearchStatus | null;
  fetchSearchStatus: () => Promise<void>;
  saveSearchSettings: (update: SearchSettingsUpdate) => Promise<boolean>;
  testSearchConnection: (payload: TestSearchPayload) => Promise<TestSearchResult>;

  // Active ingested post & Stage 4/5 Unified Pipeline state
  activePostId: string | null;
  activeThreadId: string | null;
  latestContentBrief: ContentBrief | null;
  latestResearchContext: ResearchContext | null;
  latestResearchTelemetry: ResearchTelemetry | null;
  pipelineStatus: PipelineStatus;
  pipelineSteps: Record<PipelineStepKey, PipelineStepState>;
  pipelineMessage: string | null;
  pipelineError: string | null;
  /** The open job stopped partway and can continue from the step that failed. */
  canContinue: boolean;
  /** Platforms the last run left out because the media can't be posted there. */
  skippedPlacements: SkippedPlacement[];
  pipelineStartedAt: number | null;
  pipelineFinishedAt: number | null;
  pipelineTargets: Record<string, SEOTargetResult>;
  restoredMediaAssets: PipelineMediaAsset[];
  regenerationCount: number;
  recentPosts: RecentPipelinePost[];
  recentPostsLoading: boolean;
  /** Post currently being restored from Neon (drives "Opening…" UI). */
  restoringPostId: string | null;
  isResuming: boolean;

  setActiveIngestion: (postId: string | null, brief: ContentBrief | null) => void;
  setPipelineStatus: (status: PipelineStatus) => void;
  setPipelineMeta: (patch: {
    activePostId?: string | null;
    activeThreadId?: string | null;
    pipelineMessage?: string | null;
    pipelineError?: string | null;
    canContinue?: boolean;
    regenerationCount?: number;
    pipelineStartedAt?: number | null;
    pipelineFinishedAt?: number | null;
    skippedPlacements?: SkippedPlacement[];
  }) => void;
  resetPipelineSteps: () => void;
  updatePipelineStep: (step: PipelineStepKey, patch: Partial<PipelineStepState>) => void;
  setLatestResearch: (
    ctx: ResearchContext | null,
    telemetry?: ResearchTelemetry | null,
  ) => void;
  setPipelineTargets: (targets: Record<string, SEOTargetResult>) => void;
  setRestoredMediaAssets: (assets: PipelineMediaAsset[]) => void;
  fetchRecentPosts: () => Promise<void>;
  restorePipelinePost: (postId: string) => Promise<boolean>;
  /** Permanently delete a job (media files, copy, checkpoint). Returns an error message or null. */
  deletePost: (postId: string) => Promise<string | null>;
  /** `skippedKeys` (approve only): platforms to leave out of this post. */
  resumePipeline: (action: 'approve' | 'regenerate', feedback?: string, skippedKeys?: string[]) => Promise<boolean>;

  // Uploads
  uploading: boolean;
  uploadProgress: number;
  uploadedAssets: MediaAssetItem[];
  setUploading: (uploading: boolean) => void;
  setUploadProgress: (progress: number) => void;
  addUploadedAsset: (asset: MediaAssetItem) => void;
  removeUploadedAsset: (assetId: string) => Promise<void>;
  clearUploadedAssets: () => Promise<void>;

  /** Empty the composer form for the next post. Never deletes files on the server. */
  resetComposer: () => void;
  /** Close the current job (it stays in Recent Jobs) and open a clean composer. */
  startNewPost: () => void;

  // Stage 6A: Connected Accounts & Publishing
  connectedAccounts: SocialAccountSummary[];
  youtubeOAuthConfigured: boolean;
  accountsLoading: boolean;
  accountsError: string | null;
  oauthNotice: { type: 'success' | 'error'; message: string } | null;
  isPublishing: boolean;
  publishResults: Record<string, PublishTargetResult>;
  fetchConnectedAccounts: () => Promise<void>;
  startYouTubeOAuth: () => Promise<void>;
  disconnectAccount: (accountId: string) => Promise<boolean>;
  publishPost: (
    postId: string,
    options: {
      placement_keys?: string[];
      visibility: PublishVisibility;
      account_ids?: Record<string, string>;
    },
  ) => Promise<PublishPostResponse | null>;
  setOauthNotice: (notice: { type: 'success' | 'error'; message: string } | null) => void;
}

const errorMessage = (err: unknown, fallback: string) =>
  err instanceof Error ? err.message : fallback;

export const useStudioStore = create<StudioState>((set, get) => ({
  workspaceView: 'composer',
  setWorkspaceView: (workspaceView) => set({ workspaceView }),

  specs: {},
  postType: 'short_video',
  selectedPlacements: ['instagram_reels', 'tiktok_video', 'youtube_shorts'],
  activePlacementTab: 'instagram_reels',
  caption: '',
  language: 'auto',
  competitorRefs: [],
  platformDrafts: {},
  loadingSpecs: false,
  error: null,

  setPostType: (postType) => set({ postType }),
  setCaption: (caption) => set({ caption }),
  setLanguage: (language) => set({ language }),

  addCompetitorRef: (url) => {
    const trimmed = url.trim();
    if (!trimmed) return;
    const current = get().competitorRefs;
    if (!current.includes(trimmed) && current.length < MAX_COMPETITOR_REFS) {
      set({ competitorRefs: [...current, trimmed] });
    }
  },

  removeCompetitorRef: (url) => {
    set({ competitorRefs: get().competitorRefs.filter((item) => item !== url) });
  },

  setActivePlacementTab: (specKey) => set({ activePlacementTab: specKey }),

  updatePlatformDraft: (specKey, patch) => {
    const existing = get().platformDrafts[specKey] ?? createEmptyDraft();
    set({
      platformDrafts: {
        ...get().platformDrafts,
        [specKey]: { ...existing, ...patch },
      },
    });
  },

  applyGeneratedDrafts: (draftsBySpec) => {
    const merged = { ...get().platformDrafts, ...draftsBySpec };
    const firstKey = Object.keys(draftsBySpec)[0];
    set({
      platformDrafts: merged,
      activePlacementTab: firstKey || get().activePlacementTab,
    });
  },

  togglePlacement: (specKey) => {
    const current = get().selectedPlacements;
    const isRemoving = current.includes(specKey);
    const next = isRemoving
      ? current.filter((key) => key !== specKey)
      : [...current, specKey];

    let nextActive = get().activePlacementTab;
    if (isRemoving && nextActive === specKey) {
      nextActive = next[0] ?? '';
    } else if (!isRemoving && (!nextActive || !next.includes(nextActive))) {
      nextActive = specKey;
    }

    set({ selectedPlacements: next, activePlacementTab: nextActive });
  },

  fetchSpecs: async () => {
    set({ loadingSpecs: true, error: null });
    try {
      const data = await apiFetch<PlatformSpecsMap>('/api/platform-specs');
      set({ specs: data, loadingSpecs: false });
    } catch (err) {
      set({ error: errorMessage(err, 'Unable to connect to backend API'), loadingSpecs: false });
    }
  },

  storageSettings: null,
  storageLoading: false,
  storageError: null,
  storageNotice: null,

  fetchStorageSettings: async () => {
    set({ storageLoading: true, storageError: null });
    try {
      const data = await apiFetch<StorageSettings>('/api/storage/settings');
      set({ storageSettings: data, storageLoading: false });
    } catch (err) {
      set({ storageError: errorMessage(err, 'Failed to load storage settings'), storageLoading: false });
    }
  },

  saveStorageSettings: async (update) => {
    set({ storageLoading: true, storageError: null });
    try {
      const data = await apiFetch<StorageSettings>('/api/storage/settings', {
        method: 'PUT',
        body: JSON.stringify(update),
      });
      set({ storageSettings: data, storageLoading: false });
      return true;
    } catch (err) {
      set({ storageError: errorMessage(err, 'Failed to save storage settings'), storageLoading: false });
      return false;
    }
  },

  testR2Connection: async (payload) => {
    try {
      return await apiFetch<TestR2Result>('/api/storage/test-r2', {
        method: 'POST',
        body: JSON.stringify(payload ?? {}),
      });
    } catch (err) {
      return { ok: false, message: errorMessage(err, 'Connection test failed') };
    }
  },

  setStorageNotice: (notice) => set({ storageNotice: notice }),

  searchSettings: null,
  searchLoading: false,
  searchError: null,

  fetchSearchSettings: async () => {
    set({ searchLoading: true, searchError: null });
    try {
      const data = await apiFetch<SearchSettings>('/api/search/settings');
      set({ searchSettings: data, searchLoading: false });
    } catch (err) {
      set({ searchError: errorMessage(err, 'Failed to load search settings'), searchLoading: false });
    }
  },

  searchStatus: null,

  fetchSearchStatus: async () => {
    try {
      set({ searchStatus: await apiFetch<SearchStatus>('/api/search/status') });
    } catch {
      // Keep the last known status; the panel falls back to the saved setting.
    }
  },

  saveSearchSettings: async (update) => {
    set({ searchLoading: true, searchError: null });
    try {
      const data = await apiFetch<SearchSettings>('/api/search/settings', {
        method: 'PUT',
        body: JSON.stringify(update),
      });
      set({ searchSettings: data, searchLoading: false });
      void get().fetchSearchStatus();
      return true;
    } catch (err) {
      set({ searchError: errorMessage(err, 'Failed to save search settings'), searchLoading: false });
      return false;
    }
  },

  testSearchConnection: async (payload) => {
    try {
      return await apiFetch<TestSearchResult>('/api/search/test', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    } catch (err) {
      return {
        ok: false,
        provider: payload.provider,
        message: errorMessage(err, 'Search connection test failed'),
      };
    }
  },

  activePostId: null,
  activeThreadId: null,
  latestContentBrief: null,
  latestResearchContext: null,
  latestResearchTelemetry: null,
  pipelineStatus: 'idle',
  pipelineSteps: createInitialPipelineSteps(),
  pipelineMessage: null,
  skippedPlacements: [],
  canContinue: false,
  pipelineError: null,
  pipelineStartedAt: null,
  pipelineFinishedAt: null,
  pipelineTargets: {},
  restoredMediaAssets: [],
  regenerationCount: 0,
  recentPosts: [],
  recentPostsLoading: false,
  restoringPostId: null,
  isResuming: false,

  setActiveIngestion: (postId, brief) =>
    set({ activePostId: postId, latestContentBrief: brief }),

  setPipelineStatus: (pipelineStatus) => set({ pipelineStatus }),

  setPipelineMeta: (patch) => set((state) => ({ ...state, ...patch })),

  resetPipelineSteps: () =>
    set({
      pipelineSteps: createInitialPipelineSteps(),
      pipelineError: null,
      pipelineMessage: null,
      canContinue: false,
      skippedPlacements: [],
    }),

  updatePipelineStep: (step, patch) =>
    set((state) => ({
      pipelineSteps: {
        ...state.pipelineSteps,
        [step]: {
          ...state.pipelineSteps[step],
          ...patch,
        },
      },
    })),

  setLatestResearch: (ctx, telemetry) =>
    set((state) => ({
      latestResearchContext: ctx,
      latestResearchTelemetry: telemetry !== undefined ? telemetry : state.latestResearchTelemetry,
    })),

  setPipelineTargets: (targets) => {
    const drafts = targetsToDrafts(targets);
    const keys = Object.keys(drafts);
    set((state) => ({
      pipelineTargets: targets,
      platformDrafts: { ...state.platformDrafts, ...drafts },
      selectedPlacements: keys.length > 0 ? keys : state.selectedPlacements,
      activePlacementTab: keys[0] || state.activePlacementTab,
    }));
  },

  setRestoredMediaAssets: (restoredMediaAssets) => set({ restoredMediaAssets }),

  fetchRecentPosts: async () => {
    set({ recentPostsLoading: true });
    try {
      const data = await apiFetch<{ posts: RecentPipelinePost[] }>('/api/pipeline/posts');
      set({ recentPosts: data.posts ?? [], recentPostsLoading: false });
    } catch {
      set({ recentPostsLoading: false });
    }
  },

  restorePipelinePost: async (postId) => {
    set({ pipelineError: null, restoringPostId: postId });
    try {
      const data = await apiFetch<PipelineStateResponse>(`/api/pipeline/${postId}/state`);
      // Platforms skipped at approval are no longer part of this post.
      const skippedKeys = skippedTargetKeys(data.targets);
      data.targets = withoutSkipped(data.targets);
      data.selected_placements = (data.selected_placements || []).filter((k) => !skippedKeys.includes(k));
      const nextPostType = VALID_POST_TYPES.includes(data.post_type as PostType)
        ? (data.post_type as PostType)
        : get().postType;
      const nextLang: ContentLanguage =
        data.language === 'english' || data.language === 'hinglish' || data.language === 'auto'
          ? data.language
          : 'auto';

      const steps = createInitialPipelineSteps();
      if (data.content_brief) {
        steps.ingesting = { status: 'completed', message: 'Restored ContentBrief from Neon' };
      } else if (data.status === 'needs_user_note') {
        steps.ingesting = {
          status: 'halted',
          message: data.user_action_required || 'Needs creator note',
        };
      }
      if (data.research_context) {
        steps.researching = { status: 'completed', message: 'Restored SEO Playbook from Neon' };
      }
      const targetKeys = Object.keys(data.targets || {});
      if (targetKeys.length > 0) {
        steps.generating_seo = {
          status: 'completed',
          message: `${targetKeys.length} platform package(s) loaded`,
        };
      }

      let status: PipelineStatus = 'idle';
      let nextView: WorkspaceView = 'composer';
      if (data.is_interrupted || data.status === 'awaiting_approval') {
        status = 'awaiting_approval';
        nextView = 'approval';
        steps.human_approval = {
          status: 'awaiting',
          message: 'Paused at LangGraph checkpoint — ready for review',
        };
      } else if (
        data.status === 'approved' ||
        data.status === 'published' ||
        data.status === 'partially_published'
      ) {
        status = 'approved';
        nextView = 'publish'; // approved/published jobs open on their remaining step
        steps.human_approval = {
          status: 'completed',
          message:
            data.status === 'published'
              ? 'Approved & published live'
              : 'Approved and saved to Neon',
        };
      } else if (data.status === 'needs_user_note') {
        status = 'halted';
      }

      const restoredPublishResults: Record<string, PublishTargetResult> = {};
      for (const [specKey, target] of Object.entries(data.targets || {})) {
        if (target.publish_status === 'published' || target.publish_status === 'failed') {
          restoredPublishResults[specKey] = {
            spec_key: specKey,
            platform: specKey.startsWith('youtube') ? 'youtube' : specKey.split('_')[0],
            ok: target.publish_status === 'published',
            publish_status: target.publish_status,
            external_post_id: target.external_post_id ?? null,
            published_url: target.published_url ?? null,
            published_at: target.published_at ?? null,
            error_message: target.error_message ?? null,
          };
        }
      }

      const drafts = targetsToDrafts(data.targets);
      const restoredPlacements =
        data.selected_placements.length > 0
          ? data.selected_placements
          : get().selectedPlacements;

      set({
        workspaceView: nextView,
        activePostId: data.post_id,
        activeThreadId: data.thread_id,
        postType: nextPostType,
        language: nextLang,
        caption: data.user_instructions || '',
        competitorRefs: data.competitor_refs || [],
        selectedPlacements: restoredPlacements,
        activePlacementTab: restoredPlacements[0] || get().activePlacementTab,
        latestContentBrief: data.content_brief,
        latestResearchContext: data.research_context,
        latestResearchTelemetry: data.research_telemetry ?? null,
        pipelineTargets: data.targets || {},
        publishResults: restoredPublishResults,
        restoredMediaAssets: data.media_assets || [],
        platformDrafts: { ...get().platformDrafts, ...drafts },
        regenerationCount: data.regeneration_count || 0,
        pipelineStatus: status,
        pipelineSteps: steps,
        pipelineMessage: data.user_action_required || null,
        pipelineError: null,
        canContinue: data.can_continue ?? false,
        restoringPostId: null,
      });
      return true;
    } catch (err) {
      set({ pipelineError: errorMessage(err, 'Failed to restore post state.'), restoringPostId: null });
      return false;
    }
  },

  deletePost: async (postId) => {
    try {
      await apiFetch(`/api/pipeline/${postId}`, { method: 'DELETE' });
    } catch (err) {
      return errorMessage(err, 'Failed to delete the job.');
    }
    set((state) => ({ recentPosts: state.recentPosts.filter((p) => p.id !== postId) }));
    if (get().activePostId === postId) {
      // The open job no longer exists: clear everything tied to it.
      set({
        activePostId: null,
        activeThreadId: null,
        latestContentBrief: null,
        latestResearchContext: null,
        latestResearchTelemetry: null,
        pipelineStatus: 'idle',
        pipelineSteps: createInitialPipelineSteps(),
        pipelineMessage: null,
        pipelineError: null,
        pipelineTargets: {},
        publishResults: {},
        restoredMediaAssets: [],
        regenerationCount: 0,
      });
    }
    void get().fetchRecentPosts();
    return null;
  },

  resumePipeline: async (action, feedback, skippedKeys = []) => {
    const { activePostId, selectedPlacements, platformDrafts, pipelineTargets } = get();
    if (!activePostId) return false;

    set({ isResuming: true, pipelineError: null });
    if (action === 'regenerate') {
      get().updatePipelineStep('generating_seo', {
        status: 'running',
        message: 'Regenerating SEO copy with your feedback…',
      });
      get().updatePipelineStep('human_approval', {
        status: 'pending',
        message: 'Waiting for revised copy',
      });
    }

    try {
      const editedTargets: Record<string, EditableTargetDraft> = {};
      if (action === 'approve') {
        const keys = Array.from(
          new Set([...Object.keys(pipelineTargets), ...selectedPlacements]),
        );
        for (const key of keys) {
          if (platformDrafts[key] && !skippedKeys.includes(key)) {
            editedTargets[key] = platformDrafts[key];
          }
        }
      }

      const data = await apiFetch<PipelineResumeResponse>(
        `/api/pipeline/${activePostId}/resume`,
        {
          method: 'POST',
          body: JSON.stringify({
            action,
            edited_targets: action === 'approve' ? editedTargets : undefined,
            skipped_targets: action === 'approve' && skippedKeys.length > 0 ? skippedKeys : undefined,
            feedback: action === 'regenerate' ? (feedback || '').trim() : undefined,
          }),
        },
      );

      if (data.targets) data.targets = withoutSkipped(data.targets);
      const drafts = targetsToDrafts(data.targets);
      const nextStatus: PipelineStatus = data.is_interrupted
        ? 'awaiting_approval'
        : data.status === 'approved'
          ? 'approved'
          : 'idle';

      set((state) => ({
        isResuming: false,
        pipelineStatus: nextStatus,
        regenerationCount: data.regeneration_count || 0,
        pipelineTargets: data.targets || state.pipelineTargets,
        platformDrafts: { ...state.platformDrafts, ...drafts },
        selectedPlacements: state.selectedPlacements.filter((k) => !skippedKeys.includes(k)),
        pipelineSteps: {
          ...state.pipelineSteps,
          generating_seo: {
            status: 'completed',
            message:
              action === 'regenerate'
                ? `Revision #${data.regeneration_count} generated`
                : state.pipelineSteps.generating_seo.message,
          },
          human_approval: data.is_interrupted
            ? { status: 'awaiting', message: 'Revised copy ready for approval' }
            : { status: 'completed', message: 'Approved & saved to Neon' },
        },
      }));

      if (action === 'approve' && nextStatus === 'approved') {
        // The job is saved; free the composer for the next post (job stays open here for publishing).
        get().resetComposer();
      }
      void get().fetchRecentPosts();
      return true;
    } catch (err) {
      set({
        isResuming: false,
        pipelineError: errorMessage(err, 'Failed to resume pipeline.'),
      });
      return false;
    }
  },

  uploading: false,
  uploadProgress: 0,
  uploadedAssets: [],
  setUploading: (uploading) => set({ uploading }),
  setUploadProgress: (progress) => set({ uploadProgress: progress }),
  addUploadedAsset: (asset) => {
    const inferred = asset.preflight_report?.metadata?.inferred_post_type;
    const nextPostType =
      typeof inferred === 'string' && VALID_POST_TYPES.includes(inferred as PostType)
        ? (inferred as PostType)
        : get().postType;
    set({
      uploadedAssets: [asset, ...get().uploadedAssets],
      postType: nextPostType,
    });
  },
  removeUploadedAsset: async (assetId) => {
    set({ uploadedAssets: get().uploadedAssets.filter((a) => a.asset_id !== assetId) });
    try {
      await apiFetch(`/api/uploads/${assetId}`, { method: 'DELETE' });
    } catch {
      /* ignore if already deleted on server */
    }
  },
  resetComposer: () => {
    const { uploadedAssets, restoredMediaAssets } = get();
    // Keep the open job previewable even though the composer list is emptied.
    const keepPreview =
      restoredMediaAssets.length === 0 && uploadedAssets.length > 0
        ? uploadedAssets
            .filter((a) => a.upload_status === 'confirmed')
            .map((a) => ({
              id: a.asset_id,
              filename: a.original_filename,
              mime_type: a.mime_type,
              width: a.width,
              height: a.height,
              duration_sec: a.duration_sec,
              sort_order: a.sort_order,
              storage_provider: a.storage_provider,
              preview_url: withAuthQuery(`/api/uploads/media/${a.asset_id}`),
            }))
        : restoredMediaAssets;
    set({
      uploadedAssets: [],
      uploadProgress: 0,
      caption: '',
      competitorRefs: [],
      platformDrafts: {},
      restoredMediaAssets: keepPreview,
    });
  },

  startNewPost: () => {
    get().resetComposer();
    set({
      workspaceView: 'composer',
      activePostId: null,
      activeThreadId: null,
      latestContentBrief: null,
      latestResearchContext: null,
      latestResearchTelemetry: null,
      pipelineStatus: 'idle',
      pipelineSteps: createInitialPipelineSteps(),
      pipelineMessage: null,
      pipelineError: null,
      skippedPlacements: [],
      pipelineStartedAt: null,
      pipelineFinishedAt: null,
      pipelineTargets: {},
      publishResults: {},
      restoredMediaAssets: [],
      regenerationCount: 0,
    });
    void get().fetchRecentPosts();
  },

  clearUploadedAssets: async () => {
    const assets = get().uploadedAssets;
    set({ uploadedAssets: [] });
    await Promise.allSettled(
      assets.map((a) => apiFetch(`/api/uploads/${a.asset_id}`, { method: 'DELETE' })),
    );
  },

  connectedAccounts: [],
  youtubeOAuthConfigured: false,
  accountsLoading: false,
  accountsError: null,
  oauthNotice: null,
  isPublishing: false,
  publishResults: {},

  setOauthNotice: (oauthNotice) => set({ oauthNotice }),

  fetchConnectedAccounts: async () => {
    set({ accountsLoading: true, accountsError: null });
    try {
      const data = await apiFetch<AccountsListResponse>('/api/oauth/accounts');
      set({
        connectedAccounts: data.accounts ?? [],
        youtubeOAuthConfigured: Boolean(data.configured_providers?.youtube),
        accountsLoading: false,
      });
    } catch (err) {
      set({
        accountsError: errorMessage(err, 'Failed to load connected accounts'),
        accountsLoading: false,
      });
    }
  },

  startYouTubeOAuth: async () => {
    set({ accountsError: null });
    try {
      const data = await apiFetch<{ auth_url: string }>('/api/oauth/youtube/authorize');
      window.location.href = data.auth_url;
    } catch (err) {
      set({ accountsError: errorMessage(err, 'Failed to start YouTube OAuth flow') });
    }
  },

  disconnectAccount: async (accountId) => {
    set({ accountsError: null });
    try {
      await apiFetch(`/api/oauth/accounts/${accountId}`, { method: 'DELETE' });
      set((state) => ({
        connectedAccounts: state.connectedAccounts.filter((a) => a.id !== accountId),
      }));
      return true;
    } catch (err) {
      set({ accountsError: errorMessage(err, 'Failed to disconnect account') });
      return false;
    }
  },

  publishPost: async (postId, options) => {
    set({ isPublishing: true, pipelineError: null });
    try {
      const data = await apiFetch<PublishPostResponse>(`/api/publish/${postId}`, {
        method: 'POST',
        body: JSON.stringify(options),
      });

      const nextResults = { ...get().publishResults };
      const nextTargets = { ...get().pipelineTargets };
      for (const item of data.results || []) {
        nextResults[item.spec_key] = item;
        if (nextTargets[item.spec_key]) {
          nextTargets[item.spec_key] = {
            ...nextTargets[item.spec_key],
            publish_status: item.publish_status,
            external_post_id: item.external_post_id,
            published_url: item.published_url,
            error_message: item.error_message,
            published_at: item.published_at,
          };
        }
      }

      set({
        isPublishing: false,
        publishResults: nextResults,
        pipelineTargets: nextTargets,
      });
      void get().fetchRecentPosts();
      return data;
    } catch (err) {
      set({
        isPublishing: false,
        pipelineError: errorMessage(err, 'Publishing failed.'),
      });
      return null;
    }
  },
}));
