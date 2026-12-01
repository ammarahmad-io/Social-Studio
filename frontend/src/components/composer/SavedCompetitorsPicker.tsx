import { Target } from 'lucide-react';
import { useEffect } from 'react';
import { runCompetitorIds, useCompetitorsStore } from '../../store/useCompetitorsStore';
import { useStudioStore } from '../../store/useStudioStore';

/** Composer: which saved competitor channels this run learns from (all enabled ones by default). */
export function SavedCompetitorsPicker() {
  const { competitors, excludedForRun, max_per_run, loaded, fetchCompetitors, toggleForRun } = useCompetitorsStore();
  const setWorkspaceView = useStudioStore((s) => s.setWorkspaceView);
  const enabled = competitors.filter((c) => c.enabled);
  const used = runCompetitorIds(competitors, excludedForRun, max_per_run);

  useEffect(() => {
    if (!loaded) void fetchCompetitors();
  }, [loaded, fetchCompetitors]);

  return (
    <div className="space-y-1.5">
      <span className="flex items-center justify-between text-xs font-semibold text-ink">
        <span className="flex items-center gap-1.5">
          <Target size={14} className="text-indigo-500" /> Saved competitors
        </span>
        <button
          type="button"
          onClick={() => setWorkspaceView('competitors')}
          className="font-semibold text-indigo-600 hover:underline"
        >
          Manage
        </button>
      </span>
      {enabled.length === 0 ? (
        <p className="text-[11px] text-muted">
          Save competitor channels once and every run learns from their best videos.
        </p>
      ) : (
        <>
          <ul className="flex flex-wrap gap-1.5">
            {enabled.map((c) => {
              const checked = !excludedForRun.includes(c.id);
              const overLimit = checked && !used.includes(c.id);
              return (
                <li key={c.id}>
                  <label
                    className={`chip cursor-pointer select-none ${
                      checked ? 'bg-indigo-50 text-indigo-700' : 'bg-slate-100 text-slate-500 line-through'
                    } ${overLimit ? 'opacity-60' : ''}`}
                    title={overLimit ? `Only ${max_per_run} channels are used per run` : c.handle || c.title}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleForRun(c.id)}
                      className="h-3 w-3 accent-indigo-500"
                      aria-label={c.title}
                    />
                    {c.title}
                  </label>
                </li>
              );
            })}
          </ul>
          <p className="text-[11px] text-muted">
            Learning from {used.length} channel{used.length === 1 ? '' : 's'} this run (max {max_per_run}).
          </p>
        </>
      )}
    </div>
  );
}

export default SavedCompetitorsPicker;
