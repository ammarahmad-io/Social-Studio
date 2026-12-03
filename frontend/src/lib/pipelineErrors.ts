import type { PipelineStepKey, PipelineStepState } from '../types/media';

export interface PipelineErrorInfo {
  title: string;
  hint: string;
  details: string;
}

/** Translate raw backend/provider errors into something a creator can act on. */
export function describePipelineError(raw: string): PipelineErrorInfo {
  const text = raw || '';
  if (/\b429\b|rate.?limit|too many requests|quota/i.test(text)) {
    return {
      title: 'The AI provider is busy right now',
      hint: 'We hit its usage limit for the moment. Wait about a minute, then try again. Finished steps are saved, so it continues where it stopped.',
      details: text,
    };
  }
  if (/lost connection|stream|network|failed to fetch/i.test(text)) {
    return {
      title: 'Lost connection to the studio server',
      hint: 'Check that the backend is still running, then try again. A paused job can be reopened from Recent Jobs.',
      details: text,
    };
  }
  if (/timed? ?out|timeout/i.test(text)) {
    return {
      title: 'The AI took too long to answer',
      hint: 'This is usually temporary. Please try again.',
      details: text,
    };
  }
  return { title: 'The pipeline stopped', hint: 'Finished steps are saved, so you can continue where it stopped. If it keeps happening, check the details below.', details: text };
}

/** Steps still "running" when the stream fails must not keep spinning. */
export function failRunningSteps(
  steps: Record<PipelineStepKey, PipelineStepState>,
): Record<PipelineStepKey, PipelineStepState> {
  const next = { ...steps };
  for (const key of Object.keys(next) as PipelineStepKey[]) {
    if (next[key].status === 'running') {
      next[key] = { status: 'error', message: `Stopped: ${next[key].message}` };
    }
  }
  return next;
}
