import { create } from 'zustand';
import { apiFetch } from '../lib/api';
import type { PlatformSpecsMap, PostType } from '../types/specs';
import type {
  ContentBrief,
  MediaAssetItem,
  SearchSettings,
  SearchSettingsUpdate,
  StorageSettings,
  StorageSettingsUpdate,
  TestR2Payload,
  TestR2Result,
  TestSearchPayload,
  TestSearchResult,
} from '../types/media';

export type ContentLanguage = 'auto' | 'english' | 'hinglish';

export interface PlatformDraft {
  title: string;
  caption: string;
  hashtags: string;
}

const VALID_POST_TYPES: PostType[] = ['long_video', 'short_video', 'image_carousel'];

interface StudioState {
  // Platform specs / composer
  specs: PlatformSpecsMap;
  postType: PostType;
  selectedPlacements: string[];
  activePlacementTab: string;
  caption: string; // User thoughts / instructions for AI workflow
  language: ContentLanguage;
  competitorRefs: string[];
  platformDrafts: Record<string, PlatformDraft>;
  loadingSpecs: boolean;
  error: string | null;
  setPostType: (postType: PostType) => void;
  setCaption: (caption: string) => void;
  setLanguage: (language: ContentLanguage) => void;
  addCompetitorRef: (url: string) => void;
  removeCompetitorRef: (url: string) => void;
  setActivePlacementTab: (specKey: string) => void;
  updatePlatformDraft: (specKey: string, patch: Partial<PlatformDraft>) => void;
  applyGeneratedDrafts: (draftsBySpec: Record<string, PlatformDraft>) => void;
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
  saveSearchSettings: (update: SearchSettingsUpdate) => Promise<boolean>;
  testSearchConnection: (payload: TestSearchPayload) => Promise<TestSearchResult>;

  // Active ingested post (for Stage 3A Web Research & Stage 3B SEO)
  activePostId: string | null;
  latestContentBrief: ContentBrief | null;
  setActiveIngestion: (postId: string | null, brief: ContentBrief | null) => void;

  // Uploads
  uploading: boolean;
  uploadProgress: number;
  uploadedAssets: MediaAssetItem[];
  setUploading: (uploading: boolean) => void;
  setUploadProgress: (progress: number) => void;
  addUploadedAsset: (asset: MediaAssetItem) => void;
  removeUploadedAsset: (assetId: string) => Promise<void>;
  clearUploadedAssets: () => Promise<void>;
}

const errorMessage = (err: unknown, fallback: string) =>
  err instanceof Error ? err.message : fallback;

const emptyDraft: PlatformDraft = { title: '', caption: '', hashtags: '' };

export const useStudioStore = create<StudioState>((set, get) => ({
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
    if (!current.includes(trimmed)) {
      set({ competitorRefs: [...current, trimmed] });
    }
  },

  removeCompetitorRef: (url) => {
    set({ competitorRefs: get().competitorRefs.filter((item) => item !== url) });
  },

  setActivePlacementTab: (specKey) => set({ activePlacementTab: specKey }),

  updatePlatformDraft: (specKey, patch) => {
    const existing = get().platformDrafts[specKey] ?? emptyDraft;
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

  saveSearchSettings: async (update) => {
    set({ searchLoading: true, searchError: null });
    try {
      const data = await apiFetch<SearchSettings>('/api/search/settings', {
        method: 'PUT',
        body: JSON.stringify(update),
      });
      set({ searchSettings: data, searchLoading: false });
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
  latestContentBrief: null,
  setActiveIngestion: (postId, brief) =>
    set({ activePostId: postId, latestContentBrief: brief }),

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
  clearUploadedAssets: async () => {
    const assets = get().uploadedAssets;
    set({ uploadedAssets: [] });
    await Promise.allSettled(
      assets.map((a) => apiFetch(`/api/uploads/${a.asset_id}`, { method: 'DELETE' })),
    );
  },
}));
