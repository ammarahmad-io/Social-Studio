import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { SEOTargetResult } from '../../types/media';
import { QuickStatsCard } from '../approval/QuickStatsCard';

const OK = { ok: true, errors: [], warnings: [] } as never;

function target(overrides: Partial<SEOTargetResult> = {}): SEOTargetResult {
  return {
    spec_key: 'youtube_shorts',
    label: 'YouTube Shorts',
    seo_score: 87,
    passed: true,
    revision_count: 0,
    deterministic_violations: [],
    critic_strengths: [],
    critic_feedback: [],
    generated_metadata: {},
    editor_fields: { title: 't', caption: 'c', hashtags: [] },
    telemetry: { llm_provider: 'x', llm_model: 'x', fallback_triggered: false, timings_ms: {} },
    ...overrides,
  } as SEOTargetResult;
}

describe('QuickStatsCard score breakdown', () => {
  it('shows points per category with the critic note', () => {
    render(
      <QuickStatsCard
        validation={OK}
        target={target({
          score_breakdown: {
            hook_and_title: { points: 27, note: 'Keyword-first title.' },
            discoverability: { points: 21, note: 'Good keywords.' },
            formatting: { points: 22, note: 'Clean layout.' },
            factual_accuracy: { points: 17, note: 'All claims grounded.' },
          },
        })}
      />,
    );
    expect(screen.getByText('Hook & title')).toBeTruthy();
    expect(screen.getByText('27/30')).toBeTruthy();
    expect(screen.getByText('21/25')).toBeTruthy();
    expect(screen.getByText('17/20')).toBeTruthy();
    expect(screen.getByText('Keyword-first title.')).toBeTruthy();
  });

  it('explains how scoring works, even for older jobs without a breakdown', () => {
    render(<QuickStatsCard validation={OK} target={target()} />);
    expect(screen.getByText(/How is this scored/i)).toBeTruthy();
    expect(screen.getByText('Factual accuracy')).toBeTruthy();
    expect(screen.getByText(/aren't available for this draft/i)).toBeTruthy();
  });

  it('says when the score was capped by platform-limit problems', () => {
    render(
      <QuickStatsCard
        validation={OK}
        target={target({ seo_score: 65, passed: false, deterministic_violations: ['Title is 150 chars (max 100).'] })}
      />,
    );
    expect(screen.getByText(/capped at 65/i)).toBeTruthy();
  });
});
