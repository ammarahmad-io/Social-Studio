import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import { resetStore } from '../../test/fixtures';
import type { SEOTargetResult } from '../../types/media';
import { QuickStatsCard } from '../approval/QuickStatsCard';
import { DetailsCard } from '../composer/DetailsCard';

const OK = { ok: true, errors: [], warnings: [] } as never;

function target(follows: boolean | null | undefined): SEOTargetResult {
  return {
    spec_key: 'youtube_shorts', label: 'YouTube Shorts', seo_score: 88, passed: true, revision_count: 0,
    deterministic_violations: [], critic_strengths: [], critic_feedback: [], generated_metadata: {},
    editor_fields: { title: 't', caption: 'c', hashtags: [] },
    telemetry: { llm_provider: 'x', llm_model: 'x', fallback_triggered: false, timings_ms: {} },
    follows_creator_direction: follows,
  } as SEOTargetResult;
}

beforeEach(() => resetStore());

describe('Quick Stats: creator direction', () => {
  it('confirms the draft follows the creator notes', () => {
    render(<QuickStatsCard validation={OK} target={target(true)} />);
    expect(screen.getByText('Follows your notes')).toBeTruthy();
  });

  it('flags when the draft does not follow the notes', () => {
    render(<QuickStatsCard validation={OK} target={target(false)} />);
    expect(screen.getByText(/doesn't fully follow your notes/i)).toBeTruthy();
  });

  it('says nothing when no notes were given', () => {
    render(<QuickStatsCard validation={OK} target={target(null)} />);
    expect(screen.queryByText(/follows? your notes/i)).toBeNull();
  });
});

describe('Composer notes hint', () => {
  it('tells creators they can set a focus and an exact title', () => {
    render(<DetailsCard />);
    expect(screen.getByText(/your focus comes first/i)).toBeTruthy();
    expect(screen.getByText(/Title: "/)).toBeTruthy();
  });
});

describe('Quick Stats: below the quality bar', () => {
  it('says clearly when even the best version did not reach 90% everywhere', () => {
    render(<QuickStatsCard validation={OK} target={{ ...target(null), seo_score: 74, passed: false }} />);
    expect(screen.getByText(/not every category reached 90%/i)).toBeTruthy();
  });

  it('shows nothing extra when it passed', () => {
    render(<QuickStatsCard validation={OK} target={target(null)} />);
    expect(screen.queryByText(/not every category reached 90%/i)).toBeNull();
  });
});
