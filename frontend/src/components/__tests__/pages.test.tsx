import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { pathToView, viewToPath } from '../../lib/routes';
import { resetStore } from '../../test/fixtures';
import type { RecentPipelinePost } from '../../types/media';
import { JobsPage, jobMatchesFilter } from '../../pages/JobsPage';
import { ApprovalStudio } from '../approval/ApprovalStudio';
import { TopProgressBar } from '../ui/TopProgressBar';

function makePost(overrides: Partial<RecentPipelinePost> = {}): RecentPipelinePost {
  return {
    id: 'post-1',
    thread_id: 'post-thread-1',
    post_type: 'short_video',
    status: 'awaiting_approval',
    language: 'english',
    created_at: '2026-11-26T10:00:00Z',
    updated_at: '2026-11-26T10:00:00Z',
    target_count: 2,
    preview_title: 'I Tested 5 Budget Earbuds',
    ...overrides,
  };
}

beforeEach(() => {
  resetStore({ fetchRecentPosts: vi.fn().mockResolvedValue(undefined) });
});

describe('routes', () => {
  it('maps every page to a URL and back', () => {
    for (const view of ['composer', 'approval', 'jobs', 'accounts', 'storage', 'search'] as const) {
      expect(pathToView(viewToPath(view))).toBe(view);
    }
    expect(viewToPath('jobs')).toBe('/jobs');
    expect(pathToView('/jobs/')).toBe('jobs');
    expect(pathToView('/does-not-exist')).toBe('composer');
  });
});

describe('JobsPage', () => {
  it('shows skeleton rows while the first load is in flight', () => {
    resetStore({ recentPosts: [], recentPostsLoading: true, fetchRecentPosts: vi.fn().mockResolvedValue(undefined) });
    render(<JobsPage />);
    expect(screen.getByRole('status', { name: /loading your jobs/i })).toBeTruthy();
  });

  it('shows an "Opening…" state on the job being restored and locks other rows', () => {
    resetStore({
      recentPosts: [makePost(), makePost({ id: 'post-2', preview_title: 'Second job', status: 'approved' })],
      restoringPostId: 'post-1',
      fetchRecentPosts: vi.fn().mockResolvedValue(undefined),
    });
    render(<JobsPage />);
    expect(screen.getByText('Opening…')).toBeTruthy();
    const openButtons = screen.getAllByRole('button', { name: /open|opening/i });
    expect(openButtons.every((b) => b.hasAttribute('disabled'))).toBe(true);
  });

  it('opens a job on click and filters by status', () => {
    const restorePipelinePost = vi.fn().mockResolvedValue(true);
    resetStore({
      recentPosts: [makePost(), makePost({ id: 'post-2', preview_title: 'Second job', status: 'approved' })],
      restorePipelinePost,
      fetchRecentPosts: vi.fn().mockResolvedValue(undefined),
    });
    render(<JobsPage />);
    fireEvent.click(screen.getByText('I Tested 5 Budget Earbuds'));
    expect(restorePipelinePost).toHaveBeenCalledWith('post-1');

    fireEvent.click(screen.getByRole('tab', { name: /approved/i }));
    expect(screen.queryByText('I Tested 5 Budget Earbuds')).toBeNull();
    expect(screen.getByText('Second job')).toBeTruthy();
  });

  it('groups statuses into filters', () => {
    expect(jobMatchesFilter('partially_published', 'published')).toBe(true);
    expect(jobMatchesFilter('queued', 'other')).toBe(true);
    expect(jobMatchesFilter('awaiting_approval', 'other')).toBe(false);
  });
});

describe('loaders', () => {
  it('top progress bar is visible only while something is loading', () => {
    const { container, rerender } = render(<TopProgressBar />);
    expect(container.firstElementChild!.className).toContain('opacity-0');
    resetStore({ restoringPostId: 'post-1' });
    rerender(<TopProgressBar />);
    expect(container.firstElementChild!.className).toContain('opacity-100');
  });

  it('Approval Studio shows a skeleton while a job is opening', () => {
    resetStore({ restoringPostId: 'post-1' });
    render(<ApprovalStudio onOpenAccounts={vi.fn()} onNotify={vi.fn()} />);
    expect(screen.getByRole('status', { name: /opening job/i })).toBeTruthy();
  });
});
