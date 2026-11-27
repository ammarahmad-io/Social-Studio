import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { pathToView, viewToPath } from '../../lib/routes';
import { PublishPage } from '../../pages/PublishPage';
import { useStudioStore } from '../../store/useStudioStore';
import { resetStore } from '../../test/fixtures';
import type { SEOTargetResult } from '../../types/media';
import { ApprovalStudio } from '../approval/ApprovalStudio';

function makeTarget(overrides: Partial<SEOTargetResult> = {}): SEOTargetResult {
  return {
    spec_key: 'youtube_shorts',
    label: 'YouTube Shorts',
    seo_score: 90,
    passed: true,
    revision_count: 0,
    deterministic_violations: [],
    critic_strengths: [],
    critic_feedback: [],
    generated_metadata: {},
    editor_fields: { title: 'Final Shorts Title', caption: 'Final caption text', hashtags: ['#Tech', '#Review'] },
    telemetry: { llm_provider: 't', llm_model: 't', fallback_triggered: false, timings_ms: {} },
    ...overrides,
  };
}

beforeEach(() => resetStore({ fetchRecentPosts: vi.fn().mockResolvedValue(undefined) }));
afterEach(() => vi.restoreAllMocks());

describe('publish route', () => {
  it('has its own URL', () => {
    expect(viewToPath('publish')).toBe('/publish');
    expect(pathToView('/publish')).toBe('publish');
  });
});

describe('approving redirects to the Publish page', () => {
  it('goes to /publish after a successful approve', async () => {
    const resumePipeline = vi.fn().mockImplementation(async () => {
      useStudioStore.setState({ pipelineStatus: 'approved' });
      return true;
    });
    resetStore({ pipelineStatus: 'awaiting_approval', resumePipeline, workspaceView: 'approval' });
    useStudioStore.getState().setPipelineTargets({ youtube_shorts: makeTarget() });
    render(<ApprovalStudio onOpenAccounts={vi.fn()} onNotify={vi.fn()} />);

    fireEvent.click(screen.getByRole('button', { name: /approve all/i }));
    await vi.waitFor(() => expect(useStudioStore.getState().workspaceView).toBe('publish'));
  });

  it('stays on Approval if approving fails', async () => {
    const resumePipeline = vi.fn().mockResolvedValue(false);
    resetStore({ pipelineStatus: 'awaiting_approval', resumePipeline, workspaceView: 'approval' });
    useStudioStore.getState().setPipelineTargets({ youtube_shorts: makeTarget() });
    render(<ApprovalStudio onOpenAccounts={vi.fn()} onNotify={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: /approve all/i }));
    await vi.waitFor(() => expect(resumePipeline).toHaveBeenCalled());
    expect(useStudioStore.getState().workspaceView).toBe('approval');
  });

  it('an approved job in Approval Studio offers "Continue to publish"', () => {
    resetStore({ pipelineStatus: 'approved', activePostId: 'post-1', workspaceView: 'approval' });
    useStudioStore.getState().setPipelineTargets({ youtube_shorts: makeTarget() });
    render(<ApprovalStudio onOpenAccounts={vi.fn()} onNotify={vi.fn()} />);
    fireEvent.click(screen.getAllByRole('button', { name: /continue to publish/i })[0]);
    expect(useStudioStore.getState().workspaceView).toBe('publish');
  });

  it('reopening an approved job from Recent Jobs lands on Publish', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          post_id: 'post-1', thread_id: 't', post_type: 'short_video', language: 'english', status: 'approved',
          user_instructions: '', competitor_refs: [], is_interrupted: false, interrupt_payload: null, next_nodes: [],
          regeneration_count: 0, user_action_required: null, content_brief: null, research_context: null,
          targets: { youtube_shorts: makeTarget() }, selected_placements: ['youtube_shorts'], media_assets: [],
        }),
        { status: 200 },
      ),
    );
    await useStudioStore.getState().restorePipelinePost('post-1');
    expect(useStudioStore.getState().workspaceView).toBe('publish');
  });
});

describe('PublishPage', () => {
  it('shows the final copy per platform and the publish button', () => {
    resetStore({ pipelineStatus: 'approved', activePostId: 'post-1' });
    useStudioStore.getState().setPipelineTargets({ youtube_shorts: makeTarget() });
    render(<PublishPage onOpenAccounts={vi.fn()} />);
    expect(screen.getByRole('heading', { name: /ready to publish/i })).toBeTruthy();
    expect(screen.getByText('Final Shorts Title')).toBeTruthy();
    expect(screen.getByText('Final caption text')).toBeTruthy();
    expect(screen.getByRole('button', { name: /publish now/i })).toBeTruthy();
  });

  it('celebrates a successful publish and offers a new post', () => {
    resetStore({
      pipelineStatus: 'approved',
      activePostId: 'post-1',
      publishResults: {
        youtube_shorts: {
          spec_key: 'youtube_shorts', platform: 'youtube', ok: true, publish_status: 'published',
          external_post_id: 'abc', published_url: 'https://youtu.be/abc', error_message: null,
        },
      },
    });
    useStudioStore.getState().setPipelineTargets({ youtube_shorts: makeTarget() });
    render(<PublishPage onOpenAccounts={vi.fn()} />);
    expect(screen.getByRole('heading', { name: /published/i })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /start a new post/i }));
    expect(useStudioStore.getState().workspaceView).toBe('composer');
  });

  it('without an approved job, points back to the review step', () => {
    render(<PublishPage onOpenAccounts={vi.fn()} />);
    expect(screen.getByText(/nothing to publish yet/i)).toBeTruthy();
  });
});
