import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CompetitorsPage } from '../../pages/CompetitorsPage';
import { runCompetitorIds, useCompetitorsStore } from '../../store/useCompetitorsStore';
import { useStudioStore } from '../../store/useStudioStore';
import { resetStore } from '../../test/fixtures';
import type { CompetitorChannel, CompetitorsListResponse } from '../../types/media';
import { SavedCompetitorsPicker } from '../composer/SavedCompetitorsPicker';

function channel(overrides: Partial<CompetitorChannel> = {}): CompetitorChannel {
  return {
    id: 'c1',
    platform: 'youtube',
    channel_id: 'UC1',
    handle: '@techcreator',
    title: 'Tech Creator',
    avatar_url: null,
    channel_url: 'https://www.youtube.com/@techcreator',
    subscriber_count: 1_040_000,
    video_count: 300,
    enabled: true,
    stats: { videos_sampled: 50, median_views: 26_013, shorts_share: 0.78, uploads_per_week: 8.85 },
    top_videos: [
      { video_id: 'v1', title: 'AI News: 24 Things You Need To Know', views: 176_296, outlier_score: 6.8, is_short: false },
    ],
    insights: {
      summary: 'Winners lead with a number and a curiosity gap.',
      title_patterns: ['AI News: [N] Things You Need To Know'],
      hook_and_description_patterns: [],
      tag_and_hashtag_patterns: [],
      format_notes: [],
    },
    analyzed_at: new Date().toISOString(),
    analysis_error: null,
    created_at: new Date().toISOString(),
    ...overrides,
  };
}

function listResponse(competitors: CompetitorChannel[], extra: Partial<CompetitorsListResponse> = {}): CompetitorsListResponse {
  return { competitors, has_api_key: true, max_saved: 5, max_per_run: 3, cache_hours: 24, ...extra };
}

function setCompetitors(competitors: CompetitorChannel[], extra: Partial<CompetitorsListResponse> = {}) {
  useCompetitorsStore.setState({ ...useCompetitorsStore.getInitialState(), ...listResponse(competitors, extra), loaded: true });
}

beforeEach(() => {
  resetStore();
  useCompetitorsStore.setState(useCompetitorsStore.getInitialState(), true);
});
afterEach(() => vi.restoreAllMocks());

describe('CompetitorsPage', () => {
  it('shows each channel with what the AI learned and its top outlier', () => {
    setCompetitors([channel()]);
    render(<CompetitorsPage />);
    expect(screen.getByText('Tech Creator')).toBeTruthy();
    expect(screen.getByText('Winners lead with a number and a curiosity gap.')).toBeTruthy();
    expect(screen.getByText('AI News: [N] Things You Need To Know')).toBeTruthy();
    expect(screen.getByText('6.8×')).toBeTruthy();
  });

  it('adds a channel from a pasted link', async () => {
    setCompetitors([]);
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(JSON.stringify(channel({ id: 'new', title: 'New Channel' })), { status: 200 }));
    render(<CompetitorsPage />);

    fireEvent.change(screen.getByLabelText('YouTube channel link or @handle'), { target: { value: '@newchannel' } });
    fireEvent.click(screen.getByRole('button', { name: /add competitor/i }));

    await vi.waitFor(() => expect(screen.getByText('New Channel')).toBeTruthy());
    const body = JSON.parse(String((fetchSpy.mock.calls[0][1] as RequestInit).body));
    expect(body).toEqual({ channel: '@newchannel' });
  });

  it('shows the server error when a channel cannot be added', async () => {
    setCompetitors([]);
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "We couldn't find a YouTube channel for @nobody." }), { status: 400 }),
    );
    render(<CompetitorsPage />);
    fireEvent.change(screen.getByLabelText('YouTube channel link or @handle'), { target: { value: '@nobody' } });
    fireEvent.click(screen.getByRole('button', { name: /add competitor/i }));
    await vi.waitFor(() => expect(screen.getByText(/couldn't find a YouTube channel/i)).toBeTruthy());
  });

  it('explains the missing API key and blocks adding', () => {
    setCompetitors([], { has_api_key: false });
    render(<CompetitorsPage />);
    expect(screen.getByText(/YOUTUBE_API_KEY/)).toBeTruthy();
    expect((screen.getByRole('button', { name: /add competitor/i }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('blocks adding once the limit is reached', () => {
    setCompetitors([1, 2, 3, 4, 5].map((n) => channel({ id: `c${n}`, channel_id: `UC${n}`, title: `Ch ${n}` })));
    render(<CompetitorsPage />);
    expect((screen.getByRole('button', { name: /add competitor/i }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText('5/5')).toBeTruthy();
  });
});

describe('composer: saved competitors for this run', () => {
  it('lists enabled channels and lets the creator leave one out of this run', () => {
    setCompetitors([channel(), channel({ id: 'c2', channel_id: 'UC2', title: 'Other', enabled: false })]);
    render(<SavedCompetitorsPicker />);

    expect(screen.queryByText('Other')).toBeNull(); // turned off in Settings
    const box = screen.getByRole('checkbox', { name: /tech creator/i }) as HTMLInputElement;
    expect(box.checked).toBe(true);
    fireEvent.click(box);
    expect(useCompetitorsStore.getState().excludedForRun).toEqual(['c1']);
  });

  it('shows nothing extra when no channels are saved', () => {
    setCompetitors([]);
    render(<SavedCompetitorsPicker />);
    expect(screen.getByText(/save competitor channels/i)).toBeTruthy();
  });
});

describe('runCompetitorIds', () => {
  it('sends the enabled channels minus the ones left out, capped per run', () => {
    const list = [1, 2, 3, 4].map((n) => channel({ id: `c${n}` }));
    expect(runCompetitorIds(list, ['c2'], 3)).toEqual(['c1', 'c3', 'c4']);
    expect(runCompetitorIds(list, [], 3)).toEqual(['c1', 'c2', 'c3']);
    expect(runCompetitorIds([], [], 3)).toEqual([]);
  });
});

describe('sidebar', () => {
  it('has a Competitors page with its own URL', async () => {
    const { pathToView, viewToPath } = await import('../../lib/routes');
    expect(viewToPath('competitors')).toBe('/settings/competitors');
    expect(pathToView('/settings/competitors')).toBe('competitors');
    useStudioStore.getState().setWorkspaceView('competitors');
    expect(useStudioStore.getState().workspaceView).toBe('competitors');
  });
});
