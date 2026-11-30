import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import { MAX_COMPETITOR_REFS } from '../../lib/competitorRefs';
import { useStudioStore } from '../../store/useStudioStore';
import { resetStore } from '../../test/fixtures';
import type { ReferenceCheck, SearchSettings } from '../../types/media';
import { CompetitorLinksCard } from '../approval/CompetitorLinksCard';
import { DetailsCard } from '../composer/DetailsCard';

function search(provider: string): SearchSettings {
  return { preferred_provider: provider } as unknown as SearchSettings;
}

describe('competitor reference limit', () => {
  beforeEach(() => resetStore());

  it('store ignores links past the limit', () => {
    const { addCompetitorRef } = useStudioStore.getState();
    for (let i = 0; i < MAX_COMPETITOR_REFS + 2; i++) addCompetitorRef(`https://x.com/${i}`);
    expect(useStudioStore.getState().competitorRefs).toHaveLength(MAX_COMPETITOR_REFS);
  });

  it('shows a counter and disables the input when full', () => {
    useStudioStore.setState({
      searchSettings: search('wigolo'),
      competitorRefs: ['https://a.com/1', 'https://b.com/2', 'https://c.com/3'],
    });
    render(<DetailsCard />);
    expect(screen.getByText('3/3')).toBeTruthy();
    expect((screen.getByLabelText('Competitor reference link') as HTMLInputElement).disabled).toBe(true);
  });

  it('warns that links are ignored while Web Search is off and links to settings', () => {
    useStudioStore.setState({ searchSettings: search('off'), competitorRefs: ['https://a.com/1'] });
    render(<DetailsCard />);
    expect(screen.getByText(/Web Search is off/i)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /turn it on/i }));
    expect(useStudioStore.getState().workspaceView).toBe('search');
  });

  it('shows no warning when Web Search is on', () => {
    useStudioStore.setState({ searchSettings: search('tavily'), competitorRefs: ['https://a.com/1'] });
    render(<DetailsCard />);
    expect(screen.queryByText(/Web Search is off/i)).toBeNull();
  });
});

describe('CompetitorLinksCard', () => {
  const checks: ReferenceCheck[] = [
    { url: 'https://youtube.com/watch?v=1', status: 'read', title: 'Best budget earbuds', reason: null },
    { url: 'https://instagram.com/p/2', status: 'failed', title: null, reason: 'The page had no readable text.' },
    { url: 'https://x.com/4', status: 'skipped', title: null, reason: 'Only the first 3 links are used.' },
  ];

  it('lists every link with its status and reason', () => {
    render(<CompetitorLinksCard checks={checks} takeawayCount={2} />);
    expect(screen.getByText('1 of 3 read')).toBeTruthy();
    expect(screen.getByText('Best budget earbuds')).toBeTruthy();
    expect(screen.getByText('The page had no readable text.')).toBeTruthy();
    expect(screen.getByText('Only the first 3 links are used.')).toBeTruthy();
    expect(screen.getByText(/2 packaging patterns/)).toBeTruthy();
  });

  it('renders nothing without checks', () => {
    const { container } = render(<CompetitorLinksCard checks={[]} takeawayCount={0} />);
    expect(container.innerHTML).toBe("");
  });
});
