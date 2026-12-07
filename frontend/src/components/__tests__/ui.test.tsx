import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { makeAsset, resetStore } from '../../test/fixtures';
import { useStudioStore } from '../../store/useStudioStore';
import type { SEOTargetResult } from '../../types/media';
import { ApprovalStudio } from '../approval/ApprovalStudio';
import { PlatformPicker } from '../composer/PlatformPicker';
import { StartBar } from '../composer/StartBar';
import { Sidebar } from '../layout/Sidebar';
import { PipelineRunnerPanel } from '../PipelineRunnerPanel';

function makeTarget(overrides: Partial<SEOTargetResult> = {}): SEOTargetResult {
  return {
    spec_key: 'youtube_shorts',
    label: 'YouTube Shorts',
    seo_score: 87,
    passed: true,
    revision_count: 1,
    deterministic_violations: [],
    critic_strengths: ['Strong curiosity hook'],
    critic_feedback: ['Add a price keyword'],
    generated_metadata: {},
    editor_fields: {
      title: 'I Tested 5 Budget Earbuds Under ₹2000',
      caption: 'Which one is best? #TechReview',
      hashtags: ['#Earbuds', '#TechReview'],
    },
    telemetry: { llm_provider: 'test', llm_model: 'test', fallback_triggered: false, timings_ms: {} },
    ...overrides,
  };
}

beforeEach(() => {
  resetStore();
});

describe('PlatformPicker', () => {
  it('disables placements that do not support the chosen post type', () => {
    resetStore({ postType: 'short_video', selectedPlacements: [] });
    render(<PlatformPicker />);
    const tiles = screen.getAllByRole('button');
    const longVideoTile = tiles.find((b) => b.getAttribute('title')?.startsWith('YouTube Video (Long-form)'));
    expect(longVideoTile).toBeDefined();
    expect(longVideoTile!.hasAttribute('disabled')).toBe(true);
  });

  it('toggles a compatible placement on click', () => {
    resetStore({ postType: 'short_video', selectedPlacements: [] });
    render(<PlatformPicker />);
    fireEvent.click(screen.getByTitle('Instagram Reels'));
    expect(useStudioStore.getState().selectedPlacements).toEqual(['instagram_reels']);
  });

  it('select all picks every compatible placement', () => {
    resetStore({ postType: 'short_video', selectedPlacements: [] });
    render(<PlatformPicker />);
    fireEvent.click(screen.getByLabelText('Select all'));
    expect(useStudioStore.getState().selectedPlacements.sort()).toEqual(['instagram_reels', 'youtube_shorts']);
  });
});

describe('StartBar', () => {
  it('stays disabled until media is uploaded', () => {
    resetStore({ selectedPlacements: ['youtube_shorts'], uploadedAssets: [] });
    render(<StartBar onStart={vi.fn()} onContinue={() => {}} />);
    const btn = screen.getByRole('button', { name: /start ai analysis/i });
    expect(btn.hasAttribute('disabled')).toBe(true);
    expect(screen.getByText('Upload a video or images')).toBeTruthy();
  });

  it('starts the pipeline once ready', () => {
    const onStart = vi.fn();
    resetStore({ selectedPlacements: ['youtube_shorts'], uploadedAssets: [makeAsset()] });
    render(<StartBar onStart={onStart} onContinue={() => {}} />);
    const btn = screen.getByRole('button', { name: /start ai analysis/i });
    expect(btn.hasAttribute('disabled')).toBe(false);
    fireEvent.click(btn);
    expect(onStart).toHaveBeenCalledWith(false);
  });
});

describe('PipelineRunnerPanel', () => {
  it('shows the review call-to-action when waiting for approval', () => {
    resetStore({
      uploadedAssets: [makeAsset()],
      pipelineStatus: 'awaiting_approval',
      pipelineTargets: { youtube_shorts: makeTarget() },
    });
    render(<PipelineRunnerPanel />);
    expect(screen.getByText('Needs review')).toBeTruthy();
    expect(screen.getByText('1 file ready')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /review in approval studio/i }));
    expect(useStudioStore.getState().workspaceView).toBe('approval');
  });
});

describe('Sidebar', () => {
  it('navigates to full pages instead of opening side panels', () => {
    const onCloseMobile = vi.fn();
    render(<Sidebar mobileOpen={false} onCloseMobile={onCloseMobile} />);
    fireEvent.click(screen.getByRole('button', { name: /approval/i }));
    expect(useStudioStore.getState().workspaceView).toBe('approval');
    fireEvent.click(screen.getByRole('button', { name: /recent jobs/i }));
    expect(useStudioStore.getState().workspaceView).toBe('jobs');
    fireEvent.click(screen.getByRole('button', { name: /accounts/i }));
    expect(useStudioStore.getState().workspaceView).toBe('accounts');
    fireEvent.click(screen.getByRole('button', { name: /storage/i }));
    expect(useStudioStore.getState().workspaceView).toBe('storage');
    expect(screen.getByRole('button', { name: /storage/i }).getAttribute('aria-current')).toBe('page');
    expect(onCloseMobile).toHaveBeenCalled();
  });
});

describe('ApprovalStudio', () => {
  it('shows a friendly empty state with no generated posts', () => {
    render(<ApprovalStudio onOpenAccounts={vi.fn()} onNotify={vi.fn()} />);
    expect(screen.getByText('Nothing to review yet')).toBeTruthy();
  });

  it('approves all platforms from the action bar', async () => {
    const resumePipeline = vi.fn().mockResolvedValue(true);
    const onNotify = vi.fn();
    resetStore({ pipelineStatus: 'awaiting_approval', resumePipeline });
    useStudioStore.getState().setPipelineTargets({ youtube_shorts: makeTarget() });

    render(<ApprovalStudio onOpenAccounts={vi.fn()} onNotify={onNotify} />);
    expect(screen.getByRole('tab', { name: /youtube shorts/i })).toBeTruthy();

    const approve = screen.getByRole('button', { name: /approve all/i });
    expect(approve.hasAttribute('disabled')).toBe(false);
    fireEvent.click(approve);
    await vi.waitFor(() => expect(resumePipeline).toHaveBeenCalledWith('approve', undefined, []));
    await vi.waitFor(() => expect(onNotify).toHaveBeenCalled());
  });
});

describe('Workspace status: web search', () => {
  const settings = {
    preferred_provider: 'wigolo' as const, auto_fallback: true, wigolo_base_url: 'http://127.0.0.1:3333',
    has_tavily_key: true, tavily_key_hint: null,
  };

  it('shows Wigolo while Wigolo is running', () => {
    resetStore({ searchSettings: settings, searchStatus: { active: 'wigolo', preferred_provider: 'wigolo', wigolo_online: true } });
    render(<Sidebar mobileOpen={false} onCloseMobile={vi.fn()} />);
    expect(screen.getByText('Wigolo')).toBeTruthy();
  });

  it('shows Tavily when Wigolo is down and Tavily takes over', () => {
    resetStore({ searchSettings: settings, searchStatus: { active: 'tavily', preferred_provider: 'wigolo', wigolo_online: false } });
    render(<Sidebar mobileOpen={false} onCloseMobile={vi.fn()} />);
    expect(screen.getByText('Tavily')).toBeTruthy();
    expect(screen.queryByText('Wigolo')).toBeNull();
    expect(screen.getByTitle(/wigolo isn.t running/i)).toBeTruthy();
  });

  it('says when no search can run', () => {
    resetStore({ searchSettings: settings, searchStatus: { active: 'none', preferred_provider: 'wigolo', wigolo_online: false } });
    render(<Sidebar mobileOpen={false} onCloseMobile={vi.fn()} />);
    expect(screen.getByText('Unavailable')).toBeTruthy();
  });
});
