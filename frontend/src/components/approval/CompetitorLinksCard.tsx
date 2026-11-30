import { CheckCircle2, CircleSlash, Link2, XCircle } from 'lucide-react';
import { shortRef } from '../../lib/competitorRefs';
import type { ReferenceCheck } from '../../types/media';

const STATUS_STYLE: Record<ReferenceCheck['status'], { icon: typeof CheckCircle2; className: string; label: string }> = {
  read: { icon: CheckCircle2, className: 'text-emerald-400', label: 'Read' },
  failed: { icon: XCircle, className: 'text-rose-400', label: "Couldn't read" },
  skipped: { icon: CircleSlash, className: 'text-slate-400', label: 'Skipped' },
};

interface CompetitorLinksCardProps {
  checks: ReferenceCheck[];
  takeawayCount: number;
  /** Compact variant without the card chrome, for use inside other panels. */
  bare?: boolean;
}

/** Shows, for each pasted competitor link, whether the AI actually managed to read it. */
export function CompetitorLinksCard({ checks, takeawayCount, bare = false }: CompetitorLinksCardProps) {
  if (checks.length === 0) return null;
  const readCount = checks.filter((c) => c.status === 'read').length;

  return (
    <section className={bare ? 'space-y-3' : 'card-dark space-y-3 p-5'} aria-labelledby="competitor-links-title">
      <div className="flex items-center justify-between gap-2">
        <h2 id="competitor-links-title" className="flex items-center gap-2 text-sm font-bold text-white">
          <Link2 size={15} className="text-indigo-300" /> Competitor links
        </h2>
        <span
          className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
            readCount > 0 ? 'bg-emerald-500/15 text-emerald-300' : 'bg-rose-500/15 text-rose-300'
          }`}
        >
          {readCount} of {checks.length} read
        </span>
      </div>

      <ul className="space-y-2">
        {checks.map((check) => {
          const style = STATUS_STYLE[check.status];
          const Icon = style.icon;
          return (
            <li key={check.url} className="flex items-start gap-2.5 rounded-xl bg-white/[0.04] p-2.5">
              <Icon size={16} className={`mt-0.5 shrink-0 ${style.className}`} aria-label={style.label} />
              <div className="min-w-0 flex-1 text-xs">
                <a
                  href={check.url}
                  target="_blank"
                  rel="noreferrer"
                  title={check.url}
                  className="block truncate font-semibold text-slate-100 hover:underline"
                >
                  {check.title || shortRef(check.url)}
                </a>
                {check.title && <p className="truncate text-[11px] text-slate-500">{shortRef(check.url)}</p>}
                {check.reason && <p className="mt-0.5 text-[11px] text-slate-400">{check.reason}</p>}
              </div>
            </li>
          );
        })}
      </ul>

      <p className="text-[11px] text-slate-400">
        {readCount === 0
          ? 'None of the links could be read, so the copy follows the general SEO playbook only.'
          : takeawayCount > 0
            ? `The AI pulled ${takeawayCount} packaging patterns from these. See them under Brief & research.`
            : 'The links were read, but no clear packaging patterns stood out.'}
      </p>
    </section>
  );
}

export default CompetitorLinksCard;
