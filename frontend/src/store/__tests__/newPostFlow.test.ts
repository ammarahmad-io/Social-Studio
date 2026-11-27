import { renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useFreshComposerAfterFinish } from '../../hooks/useFreshComposerAfterFinish';
import { makeAsset, resetStore } from '../../test/fixtures';
import { useStudioStore } from '../useStudioStore';

function okFetch(body: unknown) {
  return vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(body), { status: 200 }));
}

afterEach(() => vi.restoreAllMocks());

describe('resetComposer', () => {
  it('clears composer inputs without deleting any files on the server', () => {
    const fetchSpy = okFetch({});
    resetStore({
      uploadedAssets: [makeAsset()],
      caption: 'notes',
      competitorRefs: ['https://youtu.be/x'],
      selectedPlacements: ['youtube_shorts'],
      postType: 'short_video',
    });
    useStudioStore.getState().resetComposer();
    const s = useStudioStore.getState();
    expect(s.uploadedAssets).toEqual([]);
    expect(s.caption).toBe('');
    expect(s.competitorRefs).toEqual([]);
    // Preferences are kept for the next post.
    expect(s.selectedPlacements).toEqual(['youtube_shorts']);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('keeps the open job previewable by moving its media to restoredMediaAssets', () => {
    resetStore({ uploadedAssets: [makeAsset()], restoredMediaAssets: [] });
    useStudioStore.getState().resetComposer();
    expect(useStudioStore.getState().restoredMediaAssets.map((a) => a.id)).toEqual(['asset-1']);
  });
});

describe('startNewPost', () => {
  it('clears the active job and refreshes Recent Jobs', () => {
    const fetchRecentPosts = vi.fn().mockResolvedValue(undefined);
    resetStore({
      fetchRecentPosts,
      activePostId: 'post-1',
      pipelineStatus: 'approved',
      pipelineTargets: { youtube_shorts: {} as never },
      uploadedAssets: [makeAsset()],
    });
    useStudioStore.getState().startNewPost();
    const s = useStudioStore.getState();
    expect(s.activePostId).toBeNull();
    expect(s.pipelineStatus).toBe('idle');
    expect(s.pipelineTargets).toEqual({});
    expect(s.uploadedAssets).toEqual([]);
    expect(s.workspaceView).toBe('composer');
    expect(fetchRecentPosts).toHaveBeenCalled();
  });
});

describe('approving', () => {
  it('clears the composer and refreshes Recent Jobs, but keeps the job open for publishing', async () => {
    okFetch({ post_id: 'post-1', thread_id: 't', status: 'approved', is_interrupted: false, regeneration_count: 0, interrupt_payload: null, targets: {} });
    const fetchRecentPosts = vi.fn().mockResolvedValue(undefined);
    resetStore({
      fetchRecentPosts,
      activePostId: 'post-1',
      pipelineStatus: 'awaiting_approval',
      uploadedAssets: [makeAsset()],
      caption: 'notes',
    });
    const ok = await useStudioStore.getState().resumePipeline('approve');
    const s = useStudioStore.getState();
    expect(ok).toBe(true);
    expect(s.pipelineStatus).toBe('approved');
    expect(s.activePostId).toBe('post-1');
    expect(s.uploadedAssets).toEqual([]);
    expect(s.caption).toBe('');
    expect(fetchRecentPosts).toHaveBeenCalled();
  });

  it('regenerating does NOT clear the composer', async () => {
    okFetch({ post_id: 'post-1', thread_id: 't', status: 'awaiting_approval', is_interrupted: true, regeneration_count: 1, interrupt_payload: null, targets: {} });
    resetStore({ activePostId: 'post-1', pipelineStatus: 'awaiting_approval', caption: 'notes', fetchRecentPosts: vi.fn() });
    await useStudioStore.getState().resumePipeline('regenerate', 'punchier');
    expect(useStudioStore.getState().caption).toBe('notes');
  });
});

describe('useFreshComposerAfterFinish', () => {
  it('starts a fresh post when you open the Composer after a job was approved', () => {
    const fetchRecentPosts = vi.fn().mockResolvedValue(undefined);
    resetStore({ fetchRecentPosts, activePostId: 'post-1', pipelineStatus: 'approved', workspaceView: 'approval' });
    const { rerender } = renderHook(() => useFreshComposerAfterFinish());
    expect(useStudioStore.getState().activePostId).toBe('post-1');

    useStudioStore.getState().setWorkspaceView('composer');
    rerender();
    expect(useStudioStore.getState().activePostId).toBeNull();
    expect(useStudioStore.getState().pipelineStatus).toBe('idle');
  });

  it('leaves a job that still needs review alone', () => {
    resetStore({ activePostId: 'post-1', pipelineStatus: 'awaiting_approval', workspaceView: 'composer' });
    renderHook(() => useFreshComposerAfterFinish());
    expect(useStudioStore.getState().activePostId).toBe('post-1');
  });
});
