import { act, cleanup, fireEvent, render, renderHook, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { usePipelineRun } from '../../hooks/usePipelineRun';
import { useStudioStore } from '../../store/useStudioStore';
import { StartBar } from '../composer/StartBar';

class FakeEventSource {
  static opened: FakeEventSource[] = [];
  listeners: Record<string, (e: unknown) => void> = {};
  url: string;
  constructor(url: string) {
    this.url = url;
    FakeEventSource.opened.push(this);
  }
  addEventListener(name: string, fn: (e: unknown) => void) {
    this.listeners[name] = fn;
  }
  close() {}
}

const initial = useStudioStore.getState();

beforeEach(() => {
  FakeEventSource.opened = [];
  vi.stubGlobal('EventSource', FakeEventSource);
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ posts: [] }))));
  const steps = useStudioStore.getState().pipelineSteps;
  useStudioStore.setState({
    activePostId: 'job-1',
    pipelineStatus: 'error',
    pipelineError: 'Request too large',
    canContinue: true,
    pipelineSteps: {
      ...steps,
      ingesting: { status: 'completed', message: 'Understood' },
      researching: { status: 'completed', message: 'Research ready' },
      generating_seo: { status: 'error', message: 'Stopped' },
    },
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  useStudioStore.setState(initial, true);
});

describe('continuing a failed job', () => {
  it('offers Continue first and Start over second', () => {
    const onStart = vi.fn();
    const onContinue = vi.fn();
    render(<StartBar onStart={onStart} onContinue={onContinue} />);

    fireEvent.click(screen.getByRole('button', { name: /continue where it stopped/i }));

    expect(onContinue).toHaveBeenCalledOnce();
    expect(onStart).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: /start over/i })).toBeTruthy();
  });

  it('has no Continue button when nothing failed', () => {
    useStudioStore.setState({ canContinue: false });
    render(<StartBar onStart={vi.fn()} onContinue={vi.fn()} />);

    expect(screen.queryByRole('button', { name: /continue where it stopped/i })).toBeNull();
  });

  it('keeps the finished steps and restarts only the failed one, on the same job', () => {
    const { result } = renderHook(() => usePipelineRun());
    act(() => result.current.continueRun());

    const s = useStudioStore.getState();
    expect(FakeEventSource.opened[0].url).toContain('/api/pipeline/job-1/stream');
    expect(s.pipelineSteps.ingesting.status).toBe('completed');
    expect(s.pipelineSteps.researching.status).toBe('completed');
    expect(s.pipelineSteps.generating_seo.status).toBe('running');
    expect(s.pipelineStatus).toBe('running');
    expect(s.pipelineError).toBeNull();
  });

  it('can be continued again if it fails again', () => {
    const { result } = renderHook(() => usePipelineRun());
    act(() => result.current.continueRun());
    expect(useStudioStore.getState().canContinue).toBe(false);

    act(() => FakeEventSource.opened[0].listeners.error({ data: JSON.stringify({ message: 'busy' }) }));

    expect(useStudioStore.getState().canContinue).toBe(true);
    expect(useStudioStore.getState().pipelineSteps.generating_seo.status).toBe('error');
  });
});
