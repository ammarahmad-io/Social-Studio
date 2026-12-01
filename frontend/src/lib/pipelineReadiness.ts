import type { MediaAssetItem } from '../types/media';
import type { PlatformSpecsMap, PostType } from '../types/specs';
import { POST_TYPE_LABELS, supportsPostType } from './platformMeta';

/**
 * Selected platforms the uploaded media can't be posted to, per the upload preflight
 * (format, size, resolution, duration). The backend leaves these out of the run.
 */
export function getMediaMisfits(
  placementKeys: string[],
  assets: MediaAssetItem[],
): { spec_key: string; issues: string[] }[] {
  const misfits: { spec_key: string; issues: string[] }[] = [];
  for (const key of placementKeys) {
    const issues = assets.flatMap((a) => {
      const result = a.preflight_report?.placements?.[key];
      return result && !result.passed ? result.issues : [];
    });
    if (issues.length > 0) misfits.push({ spec_key: key, issues });
  }
  return misfits;
}

/** Selected placements that can actually receive the chosen post format. */
export function getCompatiblePlacements(
  selectedPlacements: string[],
  specs: PlatformSpecsMap,
  postType: PostType,
): string[] {
  return selectedPlacements.filter((key) => supportsPostType(specs[key], postType));
}

export interface ReadinessInput {
  confirmedAssetCount: number;
  compatiblePlacementCount: number;
  postType: PostType;
  uploading: boolean;
  isRunning: boolean;
  backendOnline: boolean;
  /** True when platforms are selected but the media fits none of them. */
  mediaFitsNone?: boolean;
}

export interface ReadinessItem {
  id: 'backend' | 'media' | 'platforms';
  label: string;
  done: boolean;
}

/** Checklist shown next to "Start AI Analysis" so users know exactly what is missing. */
export function getReadinessChecklist(input: ReadinessInput): ReadinessItem[] {
  return [
    {
      id: 'backend',
      label: input.backendOnline ? 'Studio server connected' : 'Start the studio server (port 8000)',
      done: input.backendOnline,
    },
    {
      id: 'media',
      label: input.uploading
        ? 'Uploading your media…'
        : input.confirmedAssetCount > 0
          ? `${input.confirmedAssetCount} file${input.confirmedAssetCount > 1 ? 's' : ''} ready`
          : 'Upload a video or images',
      done: !input.uploading && input.confirmedAssetCount > 0,
    },
    {
      id: 'platforms',
      label:
        input.compatiblePlacementCount > 0
          ? `${input.compatiblePlacementCount} platform${input.compatiblePlacementCount > 1 ? 's' : ''} selected`
          : input.mediaFitsNone
            ? "Your media doesn't fit the selected platforms"
            : `Pick a platform that supports ${POST_TYPE_LABELS[input.postType]}`,
      done: input.compatiblePlacementCount > 0,
    },
  ];
}

export function canStartPipeline(input: ReadinessInput): boolean {
  return !input.isRunning && getReadinessChecklist(input).every((item) => item.done);
}
