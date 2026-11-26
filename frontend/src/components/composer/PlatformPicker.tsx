import { Check } from 'lucide-react';
import {
  PLATFORM_NAMES,
  POST_TYPE_LABELS,
  placementShortLabel,
  platformFromKey,
  summarizePlacementRules,
  supportsPostType,
} from '../../lib/platformMeta';
import { useStudioStore } from '../../store/useStudioStore';
import { PlatformIcon } from '../ui/PlatformIcon';
import { Skeleton } from '../ui/Skeleton';

export function PlatformPicker() {
  const { specs, postType, selectedPlacements, loadingSpecs, togglePlacement } = useStudioStore();

  const entries = Object.entries(specs).sort(([, a], [, b]) => {
    const ca = supportsPostType(a, postType) ? 0 : 1;
    const cb = supportsPostType(b, postType) ? 0 : 1;
    return ca - cb;
  });
  const compatibleKeys = entries.filter(([, s]) => supportsPostType(s, postType)).map(([k]) => k);
  const allCompatibleSelected =
    compatibleKeys.length > 0 && compatibleKeys.every((k) => selectedPlacements.includes(k));

  const toggleAll = () => {
    for (const key of compatibleKeys) {
      const isSelected = selectedPlacements.includes(key);
      if (allCompatibleSelected ? isSelected : !isSelected) togglePlacement(key);
    }
  };

  return (
    <section className="card h-full p-5" aria-labelledby="platforms-title">
      <div className="mb-1 flex items-center justify-between gap-2">
        <h2 id="platforms-title" className="card-title flex items-center gap-2.5">
          <span className="step-num">2</span> Select platforms
        </h2>
        {compatibleKeys.length > 0 && (
          <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-semibold text-muted hover:text-ink">
            <input
              type="checkbox"
              checked={allCompatibleSelected}
              onChange={toggleAll}
              className="h-3.5 w-3.5 accent-indigo-500"
            />
            Select all
          </label>
        )}
      </div>
      <p className="mb-4 text-xs text-muted">
        Showing what works for <span className="font-semibold text-ink">{POST_TYPE_LABELS[postType]}</span> first.
      </p>

      {loadingSpecs ? (
        <div role="status" aria-label="Loading platforms" className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-2 2xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="flex items-center gap-2.5 rounded-2xl border border-indigo-50 p-2.5">
              <Skeleton className="h-9 w-9 rounded-xl" />
              <div className="flex-1 space-y-1.5">
                <Skeleton className="h-3 w-3/4" />
                <Skeleton className="h-2.5 w-1/2" />
              </div>
            </div>
          ))}
        </div>
      ) : entries.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-indigo-200 p-6 text-center text-xs text-muted">
          Platforms appear here once the studio server is running.
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 md:grid-cols-2 2xl:grid-cols-3">
          {entries.map(([key, spec]) => {
            const active = selectedPlacements.includes(key);
            const compatible = supportsPostType(spec, postType);
            const platform = platformFromKey(key, spec);
            const disabled = !compatible && !active;
            return (
              <button
                key={key}
                type="button"
                aria-pressed={active}
                disabled={disabled}
                onClick={() => togglePlacement(key)}
                title={
                  compatible
                    ? spec.label
                    : `${spec.label} doesn't support ${POST_TYPE_LABELS[postType]}`
                }
                className={`relative flex items-center gap-2.5 rounded-2xl border p-2.5 text-left transition ${
                  active && compatible
                    ? 'border-indigo-400 bg-indigo-50/80 shadow-[0_8px_20px_-12px_rgba(124,92,255,0.7)]'
                    : active
                      ? 'border-amber-300 bg-amber-50/70'
                      : compatible
                        ? 'border-indigo-100 bg-white/70 hover:border-indigo-300 hover:bg-white'
                        : 'cursor-not-allowed border-transparent bg-white/30 opacity-45'
                }`}
              >
                <span className="relative shrink-0">
                  <PlatformIcon platform={platform} size="md" />
                  {active && compatible && (
                    <span className="absolute -right-1.5 -top-1.5 flex h-4 w-4 items-center justify-center rounded-full bg-indigo-500 text-white ring-2 ring-white">
                      <Check size={10} strokeWidth={3.5} />
                    </span>
                  )}
                </span>
                <span className="min-w-0">
                  <span className="block truncate text-xs font-bold text-ink">
                    {PLATFORM_NAMES[platform] === 'Platform' ? spec.label : PLATFORM_NAMES[platform]}
                  </span>
                  <span className="block truncate text-[10px] text-muted">
                    {placementShortLabel(key, spec)}
                    {compatible && summarizePlacementRules(spec) ? ` · ${summarizePlacementRules(spec)}` : ''}
                    {!compatible && active ? ' · skipped' : ''}
                  </span>
                </span>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}

export default PlatformPicker;
