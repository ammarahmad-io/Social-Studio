import { ArrowRight, Check, Circle, LoaderCircle, RefreshCw } from 'lucide-react';
import { useState } from 'react';
import {
  canStartPipeline,
  getCompatiblePlacements,
  getReadinessChecklist,
} from '../../lib/pipelineReadiness';
import { useStudioStore } from '../../store/useStudioStore';

interface StartBarProps {
  onStart: (forceRefreshPlaybook: boolean) => void;
}

export function StartBar({ onStart }: StartBarProps) {
  const { uploadedAssets, specs, selectedPlacements, postType, uploading, pipelineStatus, error, isResuming } =
    useStudioStore();
  const [forceRefresh, setForceRefresh] = useState(false);

  const isRunning = pipelineStatus === 'running';
  const readinessInput = {
    confirmedAssetCount: uploadedAssets.filter((a) => a.upload_status === 'confirmed').length,
    compatiblePlacementCount: getCompatiblePlacements(selectedPlacements, specs, postType).length,
    postType,
    uploading,
    isRunning,
    backendOnline: !error,
  };
  const checklist = getReadinessChecklist(readinessInput);
  const ready = canStartPipeline(readinessInput) && !isResuming;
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

      <button
        type="button"
        onClick={() => onStart(forceRefresh)}
        disabled={!ready}
        className="btn-primary shrink-0 px-6 py-3.5 text-[0.95rem]"
      >
        {isRunning ? (
          <>
            <LoaderCircle size={18} className="animate-spin" /> Analyzing…
          </>
        ) : (
          <>
            {hasPreviousRun ? 'Run AI Analysis Again' : 'Start AI Analysis'} <ArrowRight size={18} />
          </>
        )}
      </button>
    </section>
  );
}

export default StartBar;
