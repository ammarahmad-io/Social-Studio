import { AlertCircle, Check, Lightbulb } from 'lucide-react';
import type { TargetValidationResult } from '../../lib/platformLimits';
import { CATEGORY_PASS_PERCENT } from '../../lib/scoreRubric';
import type { SEOTargetResult } from '../../types/media';
import { ScoreRing } from '../ui/ScoreRing';
import { ScoreBreakdownSection } from './ScoreBreakdownSection';

interface QuickStatsCardProps {
  target?: SEOTargetResult;
  validation: TargetValidationResult;
}

/** Score ring + critic highlights for the active platform. */
export function QuickStatsCard({ target, validation }: QuickStatsCardProps) {
  const strengths = target?.critic_strengths ?? [];
  const feedback = target?.critic_feedback ?? [];
  const violations = target?.deterministic_violations ?? [];

  return (
    <section className="card-dark p-5" aria-labelledby="quick-stats-title">
      <h2 id="quick-stats-title" className="mb-4 text-base font-bold text-white">
        Quick Stats
      </h2>

      {target ? (
        <div className="flex items-center gap-4">
          <ScoreRing score={target.seo_score} size={104} />
          <ul className="min-w-0 flex-1 space-y-2 text-xs">
            <li className="flex items-center gap-2 text-slate-200">
              <span
                className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full ${
                  validation.ok ? 'bg-emerald-400 text-emerald-950' : 'bg-rose-400 text-rose-950'
                }`}
              >
                {validation.ok ? <Check size={10} strokeWidth={3.5} /> : <AlertCircle size={10} />}
              </span>
              {validation.ok ? 'Within platform limits' : `${validation.errors.length} limit issue(s)`}
            </li>
            <li className="flex items-center gap-2 text-slate-200">
              <span
                className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full ${
                  target.passed ? 'bg-emerald-400 text-emerald-950' : 'bg-amber-400 text-amber-950'
                }`}
              >
                {target.passed ? <Check size={10} strokeWidth={3.5} /> : <AlertCircle size={10} />}
              </span>
              {target.passed ? 'Passed AI critic' : 'Critic suggests tweaks'}
            </li>
            {typeof target.follows_creator_direction === 'boolean' && (
              <li className="flex items-center gap-2 text-slate-200">
                <span
                  className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full ${
                    target.follows_creator_direction ? 'bg-emerald-400 text-emerald-950' : 'bg-amber-400 text-amber-950'
                  }`}
                >
                  {target.follows_creator_direction ? <Check size={10} strokeWidth={3.5} /> : <AlertCircle size={10} />}
                </span>
                {target.follows_creator_direction ? 'Follows your notes' : "Doesn't fully follow your notes"}
              </li>
            )}
            <li className="text-slate-400">
              {target.revision_count > 0
                ? `Improved over ${target.revision_count} revision${target.revision_count > 1 ? 's' : ''}`
                : 'First draft'}
            </li>
          </ul>
        </div>
      ) : (
        <p className="text-xs text-slate-400">No AI score for this platform yet.</p>
      )}

      {target && !target.passed && (
        <p className="mt-4 rounded-xl border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-[11px] leading-snug text-amber-100">
          Not every category reached {CATEGORY_PASS_PERCENT}%, even after automatic rewrites. This is the best version found. Use{' '}
          <b>Regenerate</b> with specific feedback below, or edit it yourself.
        </p>
      )}

      {target && <ScoreBreakdownSection target={target} />}

      {(strengths.length > 0 || feedback.length > 0 || violations.length > 0) && (
        <div className="mt-4 space-y-3 border-t border-white/10 pt-4">
          {strengths.length > 0 && (
            <div>
              <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-300/80">
                What works
              </p>
              <ul className="space-y-1.5">
                {strengths.slice(0, 3).map((s, i) => (
                  <li key={i} className="flex gap-2 text-xs leading-snug text-slate-300">
                    <Check size={13} className="mt-0.5 shrink-0 text-emerald-400" />
                    <span className="line-clamp-3" title={s}>{s}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {(feedback.length > 0 || violations.length > 0) && (
            <div>
              <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-amber-300/80">
                Ideas to improve
              </p>
              <ul className="space-y-1.5">
                {violations.slice(0, 2).map((v, i) => (
                  <li key={`v${i}`} className="flex gap-2 text-xs leading-snug text-rose-200">
                    <AlertCircle size={13} className="mt-0.5 shrink-0 text-rose-400" />
                    <span className="line-clamp-3" title={v}>{v}</span>
                  </li>
                ))}
                {feedback.slice(0, 3).map((f, i) => (
                  <li key={`f${i}`} className="flex gap-2 text-xs leading-snug text-slate-300">
                    <Lightbulb size={13} className="mt-0.5 shrink-0 text-amber-300" />
                    <span className="line-clamp-3" title={f}>{f}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

export default QuickStatsCard;
