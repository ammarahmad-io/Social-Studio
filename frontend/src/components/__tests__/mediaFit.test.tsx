import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import { getMediaMisfits } from '../../lib/pipelineReadiness';
import { useStudioStore } from '../../store/useStudioStore';
import { makeAsset, resetStore } from '../../test/fixtures';
import { StartBar } from '../composer/StartBar';
import { PipelineRunnerPanel } from '../PipelineRunnerPanel';

const WEBM_ISSUE = 'Format video/webm not allowed (accepted: video/mp4, video/quicktime).';

function webmAsset() {
  return makeAsset({
    mime_type: 'video/webm',
    preflight_report: {
      placements: {
        youtube_shorts: { label: 'YouTube Shorts', passed: true, issues: [] },
        instagram_reels: { label: 'Instagram Reels', passed: false, issues: [WEBM_ISSUE] },
      },
      all_passed: false,
    },
  });
}

beforeEach(() => resetStore());

describe('getMediaMisfits', () => {
  it('lists selected platforms the uploaded media fails', () => {
    expect(getMediaMisfits(['youtube_shorts', 'instagram_reels'], [webmAsset()])).toEqual([
      { spec_key: 'instagram_reels', issues: [WEBM_ISSUE] },
    ]);
  });

  it('ignores platforms that are not selected', () => {
    expect(getMediaMisfits(['youtube_shorts'], [webmAsset()])).toEqual([]);
  });
});

describe('StartBar', () => {
  it('warns which platforms will be skipped before starting', () => {
    useStudioStore.setState({
      uploadedAssets: [webmAsset()],
      selectedPlacements: ['youtube_shorts', 'instagram_reels'],
      postType: 'short_video',
    });
    render(<StartBar onStart={() => {}} onContinue={() => {}} />);
    expect(screen.getByText(/will be skipped/i)).toBeTruthy();
    expect(screen.getByText(WEBM_ISSUE)).toBeTruthy();
    expect(screen.getByText('1 platform selected')).toBeTruthy();
  });

  it('blocks starting when the media fits none of the selected platforms', () => {
    useStudioStore.setState({
      uploadedAssets: [webmAsset()],
      selectedPlacements: ['instagram_reels'],
      postType: 'short_video',
    });
    render(<StartBar onStart={() => {}} onContinue={() => {}} />);
    expect(screen.getByText(/doesn't fit the selected platforms/i)).toBeTruthy();
    expect((screen.getByRole('button', { name: /start ai analysis/i }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe('PipelineRunnerPanel', () => {
  it('shows platforms the run left out and why', () => {
    useStudioStore.setState({
      pipelineStatus: 'running',
      skippedPlacements: [{ spec_key: 'instagram_reels', label: 'Instagram Reels', issues: [WEBM_ISSUE] }],
    });
    render(<PipelineRunnerPanel />);
    expect(screen.getByText(/skipped instagram reels/i)).toBeTruthy();
  });
});
