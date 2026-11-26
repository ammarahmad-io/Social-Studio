import { describe, expect, it } from 'vitest';
import { createInitialPipelineSteps } from '../../store/useStudioStore';
import { describePipelineError, failRunningSteps } from '../pipelineErrors';

const GROQ_429 =
  "Error code: 429 - {'error': {'message': 'Rate limit reached for model `openai/gpt-oss-120b` in organization `org_x` service tier `on_demand` on tokens per minute (TPM): Limit 8000, Used 5113, Requested 5456. Please try again in 19.2675s.', 'type': 'tokens', 'code': 'rate_limit_exceeded'}}";

describe('describePipelineError', () => {
  it('turns provider rate limits into a friendly, actionable message', () => {
    const info = describePipelineError(GROQ_429);
    expect(info.title).toBe('The AI provider is busy right now');
    expect(info.hint).toMatch(/wait about a minute/i);
    expect(info.details).toBe(GROQ_429);
  });

  it('explains a dropped stream', () => {
    expect(describePipelineError('Lost connection to the pipeline stream.').title).toBe('Lost connection to the studio server');
  });

  it('falls back to a generic title but keeps the raw text', () => {
    const info = describePipelineError('Something odd');
    expect(info.title).toBe('The pipeline stopped');
    expect(info.details).toBe('Something odd');
  });
});

describe('failRunningSteps', () => {
  it('marks only in-flight steps as failed', () => {
    const steps = createInitialPipelineSteps();
    steps.ingesting = { status: 'completed', message: 'done' };
    steps.generating_seo = { status: 'running', message: 'Generating SEO (3/3)…' };

    const next = failRunningSteps(steps);
    expect(next.ingesting.status).toBe('completed');
    expect(next.generating_seo).toEqual({ status: 'error', message: 'Stopped: Generating SEO (3/3)…' });
    expect(next.human_approval.status).toBe('pending');
  });
});
