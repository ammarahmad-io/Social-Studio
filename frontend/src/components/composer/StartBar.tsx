import { AlertTriangle, ArrowRight, Check, Circle, LoaderCircle, RefreshCw } from 'lucide-react';
import { useState } from 'react';
import {
  canStartPipeline,
  getCompatiblePlacements,
  getMediaMisfits,
  getReadinessChecklist,
} from '../../lib/pipelineReadiness';
import { placementDisplayName } from '../../lib/platformMeta';
import { useStudioStore } from '../../store/useStudioStore';

interface StartBarProps {
  onStart: (forceRefreshPlaybook: boolean) => void;
  onContinue: () => void;
}

export function StartBar({ onStart, onContinue }: StartBarProps) {
  const { activePostId, canContinue, restoredMediaAssets, uploadedAssets, specs, selectedPlacements, postType, uploading, pipelineStatus, error, isResuming } =
    useStudioStore();
  const [forceRefresh, setForceRefresh] = useState(false);

  const isRunning = pipelineStatus === 'running';
  const confirmedAssets = uploadedAssets.filter((a) => a.upload_status === 'confirmed');
  const compatible = getCompatiblePlacements(selectedPlacements, specs, postType);
  // Platforms the media can't be posted to are skipped by the pipeline, so tell the user up front.
  const misfits = getMediaMisfits(compatible, confirmedAssets);
  const fittingCount = compatible.length - misfits.length;
  const readinessInput = {
    confirmedAssetCount: confirmedAssets.length,
    compatiblePlacementCount: fittingCount,
    postType,
    uploading,
    isRunning,
    backendOnline: !error,
    mediaFitsNone: compatible.length > 0 && fittingCount === 0,
  };
  const checklist = getReadinessChecklist(readinessInput);
  const ready = canStartPipeline(readinessInput) && !isResuming;
  // Only for the job's own media: a newly uploaded file is a new job.
  const sameMedia =
    confirmedAssets.length === 0 || confirmedAssets.some((a) => restoredMediaAssets.some((r) => r.id === a.asset_id));
  const showContinue = canContinue && Boolean(activePostId) && sameMedia && !isRunning;
  const hasPreviousRun = pipelineStatus !== 'idle' && pipelineStatus !== 'running';

  return (
    <section className="card flex flex-col gap-4 p-5 sm:p-6 lg:flex-row lg:items-center lg:justify-between">
      <div className="space-y-2">
        <ul className="flex flex-wrap gap-x-5 gap-y-2" aria-label="Ready to start checklist">
          {checklist.map((item) => (
            <li key={item.id} className="flex items-center gap-2 text-xs">
              {item.done ? (
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-100 text-emerald-600">
                  <Check size={12} strokeWidth={3} />
                </span>
              ) : (
                <Circle size={20} className="text-indigo-200" />
              )}
              <span className={item.done ? 'font-medium text-ink' : 'text-muted'}>{item.label}</span>
            </li>
          ))}
        </ul>
        {misfits.length > 0 && !isRunning && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900" role="note">
            <p className="flex items-center gap-1.5 font-semibold">
              <AlertTriangle size={13} className="text-amber-600" />
              {fittingCount > 0
                ? `Will be skipped (your media doesn't fit):`
                : "Your media doesn't fit these platforms:"}
            </p>
            <ul className="mt-1 space-y-0.5">
              {misfits.map((m) => (
                <li key={m.spec_key}>
                  <b>{placementDisplayName(m.spec_key, specs[m.spec_key])}</b>:{' '}
                  {m.issues.map((issue) => (
                    <span key={issue}>{issue}</span>
                  ))}
                </li>
              ))}
            </ul>
          </div>
        )}
        <label className="inline-flex cursor-pointer items-center gap-2 text-[11px] text-muted hover:text-ink">
          <input
            type="checkbox"
            checked={forceRefresh}
            onChange={(e) => setForceRefresh(e.target.checked)}
            disabled={isRunning}
            className="h-3.5 w-3.5 accent-indigo-500"
          />
          <RefreshCw size={12} /> Skip saved research and search fresh (uses search credits)
        </label>
      </div>

      <div className="flex shrink-0 flex-col gap-2">
        {showContinue && (
          <button
            type="button"
            onClick={onContinue}
            disabled={Boolean(error)}
            className="btn-primary px-6 py-3.5 text-[0.95rem]"
            title="Finished steps are saved, so only the step that failed runs again"
          >
            Continue where it stopped <ArrowRight size={18} />
          </button>
        )}
        <button
          type="button"
          onClick={() => onStart(forceRefresh)}
          disabled={!ready}
          className={showContinue ? 'btn-ghost' : 'btn-primary px-6 py-3.5 text-[0.95rem]'}
        >
          {isRunning ? (
            <>
              <LoaderCircle size={18} className="animate-spin" /> Analyzing…
            </>
          ) : showContinue ? (
            'Start over'
          ) : (
            <>
              {hasPreviousRun ? 'Run AI Analysis Again' : 'Start AI Analysis'} <ArrowRight size={18} />
            </>
          )}
        </button>
      </div>
    </section>
  );
}

export default StartBar;
