import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useStudioStore } from '../../store/useStudioStore';
import { resetStore } from '../../test/fixtures';
import type { SEOTargetResult } from '../../types/media';
import { ApprovalStudio } from '../approval/ApprovalStudio';

function makeTarget(specKey: string, caption = 'A fine caption', overrides: Partial<SEOTargetResult> = {}): SEOTargetResult {
  return {
    spec_key: specKey,
    label: specKey,
    seo_score: 85,
    passed: true,
    revision_count: 0,
    deterministic_violations: [],
    critic_strengths: [],
    critic_feedback: [],
    generated_metadata: {},
    editor_fields: { title: 'Good title', caption, hashtags: ['#Tech'] },
    telemetry: { llm_provider: 't', llm_model: 't', fallback_triggered: false, timings_ms: {} },
    ...overrides,
  };
}

const TOO_LONG_FOR_INSTAGRAM = 'x'.repeat(2300); // Reels caption limit is 2200

beforeEach(() => resetStore({ fetchRecentPosts: vi.fn().mockResolvedValue(undefined) }));
afterEach(() => vi.restoreAllMocks());

describe('skipping a platform in Approval Studio', () => {
  function renderWithInvalidInstagram(resumePipeline = vi.fn().mockResolvedValue(true)) {
    resetStore({ pipelineStatus: 'awaiting_approval', resumePipeline, workspaceView: 'approval' });
    useStudioStore.getState().setPipelineTargets({
      youtube_shorts: makeTarget('youtube_shorts'),
      instagram_reels: makeTarget('instagram_reels', TOO_LONG_FOR_INSTAGRAM),
    });
    render(<ApprovalStudio onOpenAccounts={vi.fn()} onNotify={vi.fn()} />);
    return resumePipeline;
  }

  it('lets the creator skip the broken platform and approve the rest', async () => {
    const resumePipeline = renderWithInvalidInstagram();

    const approve = screen.getByRole('button', { name: /approve all/i }) as HTMLButtonElement;
    expect(approve.disabled).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: 'Skip Instagram Reels' }));

    const approveOne = screen.getByRole('button', { name: /approve 1 platform/i }) as HTMLButtonElement;
    expect(approveOne.disabled).toBe(false);
    fireEvent.click(approveOne);

    await vi.waitFor(() =>
      expect(resumePipeline).toHaveBeenCalledWith('approve', undefined, ['instagram_reels']),
    );
  });

  it('can include a skipped platform again', () => {
    renderWithInvalidInstagram();
    fireEvent.click(screen.getByRole('button', { name: 'Skip Instagram Reels' }));
    fireEvent.click(screen.getByRole('tab', { name: /instagram reels/i }));
    fireEvent.click(screen.getByRole('button', { name: /include this platform/i }));
    expect((screen.getByRole('button', { name: /approve all/i }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('never offers to skip the only remaining platform', () => {
    resetStore({ pipelineStatus: 'awaiting_approval', workspaceView: 'approval' });
    useStudioStore.getState().setPipelineTargets({ instagram_reels: makeTarget('instagram_reels', TOO_LONG_FOR_INSTAGRAM) });
    render(<ApprovalStudio onOpenAccounts={vi.fn()} onNotify={vi.fn()} />);
    expect(screen.queryByRole('button', { name: /^skip/i })).toBeNull();
  });
});

describe('store: resumePipeline with skipped platforms', () => {
  it('sends skipped_targets and drops skipped platforms from the result', async () => {
    resetStore({ activePostId: 'post-1', pipelineStatus: 'awaiting_approval' });
    useStudioStore.getState().setPipelineTargets({
      youtube_shorts: makeTarget('youtube_shorts'),
      instagram_reels: makeTarget('instagram_reels'),
    });
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          post_id: 'post-1', status: 'approved', is_interrupted: false, regeneration_count: 0,
          targets: {
            youtube_shorts: makeTarget('youtube_shorts', 'A fine caption', { publish_status: 'approved' }),
            instagram_reels: makeTarget('instagram_reels', 'A fine caption', { publish_status: 'skipped' }),
          },
        }),
        { status: 200 },
      ),
    );

    await useStudioStore.getState().resumePipeline('approve', undefined, ['instagram_reels']);

    const body = JSON.parse(String((fetchSpy.mock.calls[0][1] as RequestInit).body));
    expect(body.skipped_targets).toEqual(['instagram_reels']);
    expect(Object.keys(body.edited_targets)).toEqual(['youtube_shorts']);
    expect(Object.keys(useStudioStore.getState().pipelineTargets)).toEqual(['youtube_shorts']);
  });
});
