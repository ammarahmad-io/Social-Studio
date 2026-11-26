import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { pathToView, viewToPath } from '../../lib/routes';
import { resetStore } from '../../test/fixtures';
import { useStudioStore } from '../../store/useStudioStore';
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

describe('deleting a job', () => {
  afterEach(() => vi.restoreAllMocks());

  it('asks for confirmation, then deletes and reports it', async () => {
    const deletePost = vi.fn().mockResolvedValue(null);
    resetStore({ recentPosts: [makePost()], deletePost, fetchRecentPosts: vi.fn().mockResolvedValue(undefined) });
    render(<JobsPage />);

    fireEvent.click(screen.getByRole('button', { name: /delete job: i tested 5 budget earbuds/i }));
    expect(screen.getByRole('alertdialog', { name: /delete this job/i })).toBeTruthy();
    expect(deletePost).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /^delete job$/i }));
    await vi.waitFor(() => expect(deletePost).toHaveBeenCalledWith('post-1'));
    await vi.waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(screen.getByText(/deleted “i tested 5 budget earbuds”/i)).toBeTruthy();
  });

  it('keeps the dialog open and shows the error if delete fails', async () => {
    const deletePost = vi.fn().mockResolvedValue('Post not found.');
    resetStore({ recentPosts: [makePost()], deletePost, fetchRecentPosts: vi.fn().mockResolvedValue(undefined) });
    render(<JobsPage />);
    fireEvent.click(screen.getByRole('button', { name: /delete job: /i }));
    fireEvent.click(screen.getByRole('button', { name: /^delete job$/i }));
    await vi.waitFor(() => expect(screen.getByText('Post not found.')).toBeTruthy());
    expect(screen.getByRole('alertdialog')).toBeTruthy();
  });

  it('"Only free up storage" explains when there is nothing to free, on the row itself', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ deleted_assets: 0, freed_bytes: 0 }), { status: 200 }),
    );
    resetStore({ recentPosts: [makePost()], fetchRecentPosts: vi.fn().mockResolvedValue(undefined) });
    render(<JobsPage />);
    fireEvent.click(screen.getByRole('button', { name: /delete job: /i }));
    fireEvent.click(screen.getByRole('button', { name: /only free up storage/i }));
    await vi.waitFor(() => expect(screen.getByText(/nothing to free/i)).toBeTruthy());
  });

  it('store.deletePost removes the job and clears it if it was open', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    resetStore({
      recentPosts: [makePost(), makePost({ id: 'post-2' })],
      activePostId: 'post-1',
      pipelineStatus: 'awaiting_approval',
      fetchRecentPosts: vi.fn().mockResolvedValue(undefined),
    });
    const err = await useStudioStore.getState().deletePost('post-1');
    const st = useStudioStore.getState();
    expect(err).toBeNull();
    expect(st.recentPosts.map((p) => p.id)).toEqual(['post-2']);
    expect(st.activePostId).toBeNull();
    expect(st.pipelineStatus).toBe('idle');
    expect(vi.mocked(globalThis.fetch).mock.calls[0][0]).toMatch(/\/api\/pipeline\/post-1$/);
  });
});
