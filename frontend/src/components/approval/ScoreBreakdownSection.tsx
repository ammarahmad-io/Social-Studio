import { ChevronDown, Info } from 'lucide-react';
import { CATEGORY_PASS_PERCENT, SCORE_RUBRIC, VIOLATION_SCORE_CAP } from '../../lib/scoreRubric';
import type { SEOTargetResult } from '../../types/media';

function barColor(ratio: number): string {
  if (ratio >= CATEGORY_PASS_PERCENT / 100) return 'from-emerald-400 to-teal-400';
  if (ratio >= 0.6) return 'from-indigo-400 to-violet-400';
  return 'from-amber-400 to-orange-400';
}

/** Explains the quality score: points per rubric category, plus how the grading works. */
export function ScoreBreakdownSection({ target }: { target: SEOTargetResult }) {
  const breakdown = target.score_breakdown ?? null;
  const violationCount = target.deterministic_violations?.length ?? 0;
  const capped = violationCount > 0 && target.seo_score <= VIOLATION_SCORE_CAP;

  return (
    <div className="mt-4 space-y-3 border-t border-white/10 pt-4">
      <p className="text-[11px] font-semibold uppercase tracking-wider text-indigo-300/80">Score breakdown</p>

      <ul className="space-y-2.5">
        {SCORE_RUBRIC.map((cat) => {
          const item = breakdown?.[cat.key];
          const ratio = item ? item.points / cat.max : 0;
          return (
            <li key={cat.key} title={cat.asks}>
              <div className="flex items-baseline justify-between gap-2 text-xs">
                <span className="font-semibold text-slate-200">{cat.label}</span>
                <span className="font-mono text-[11px] text-slate-400">
                  {item ? `${item.points}/${cat.max}` : `–/${cat.max}`}
                </span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-white/10">
                {item && (
                  <div
                    className={`h-full rounded-full bg-gradient-to-r ${barColor(ratio)}`}
                    style={{ width: `${Math.round(ratio * 100)}%` }}
                  />
                )}
              </div>
              {item?.note && <p className="mt-1 text-[11px] leading-snug text-slate-400">{item.note}</p>}
            </li>
          );
        })}
      </ul>

      {!breakdown && (
        <p className="text-[11px] text-slate-500">
          Per-category points aren't available for this draft (older job, or the AI didn't return them). Regenerate to get them.
        </p>
      )}

      {capped && (
        <p className="flex gap-1.5 rounded-lg bg-rose-500/10 px-2.5 py-2 text-[11px] leading-snug text-rose-200">
          <Info size={13} className="mt-px shrink-0" />
          Score capped at {VIOLATION_SCORE_CAP} because the draft breaks {violationCount} hard rule
          {violationCount > 1 ? 's' : ''} (platform limits or invented links). See below.
        </p>
      )}

      <details className="group rounded-xl bg-white/[0.04] px-3 py-2 text-[11px] leading-relaxed text-slate-300">
        <summary className="flex cursor-pointer list-none items-center justify-between font-semibold text-slate-200">
          How is this scored?
          <ChevronDown size={14} className="transition group-open:rotate-180" />
        </summary>
        <div className="mt-2 space-y-2">
          <p>
            A second AI (the <b>critic</b>) grades the draft out of 100, comparing it with the facts from your video and
            the SEO playbook from research:
          </p>
          <ul className="space-y-1">
            {SCORE_RUBRIC.map((cat) => (
              <li key={cat.key}>
                <b className="text-slate-100">
                  {cat.label} ({cat.max})
                </b>
                : {cat.asks}
              </li>
            ))}
          </ul>
          <p>
            <b className="text-slate-100">Hard rules</b> are checked by code, not AI: platform limits (title length,
            hashtag count, YouTube chapters need 3+ entries of 10s+) and no links that aren't in your notes. Breaking
            any fails the draft and caps the score at {VIOLATION_SCORE_CAP}.
          </p>
          <p>
            Each draft is graded twice (three times if the grades disagree) and the middle grade is used, because AI
            graders vary. It <b className="text-slate-100">passes</b> when every category reaches{' '}
            {CATEGORY_PASS_PERCENT}% with no broken limits. Otherwise the AI rewrites only the weak parts (up to 6 times)
            before showing you the <b className="text-slate-100">best</b> version.
          </p>
          <p className="text-slate-400">
            The score grades the writing, not future views. It's for the AI's draft and doesn't change as you edit; the
            limits check above does.
          </p>
        </div>
      </details>
    </div>
  );
}

export default ScoreBreakdownSection;
