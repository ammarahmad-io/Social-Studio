import { Target } from 'lucide-react';
import type { RunCompetitorChannel } from '../../types/media';

interface CompetitorChannelsCardProps {
  channels: RunCompetitorChannel[];
  /** Full detail (patterns + example winners) for the Brief & research drawer. */
  detailed?: boolean;
}

/** Which saved competitor channels this run learned from, and what it took from them. */
export function CompetitorChannelsCard({ channels, detailed = false }: CompetitorChannelsCardProps) {
  if (channels.length === 0) return null;

  return (
    <section className={detailed ? 'space-y-3' : 'card-dark space-y-3 p-5'} aria-labelledby="competitor-channels-title">
      <h2 id="competitor-channels-title" className="flex items-center gap-2 text-sm font-bold text-white">
        <Target size={15} className="text-indigo-300" /> Learned from {channels.length} competitor
        {channels.length > 1 ? 's' : ''}
      </h2>
      <ul className="space-y-2.5">
        {channels.map((ch) => (
          <li key={ch.channel_id} className="rounded-xl bg-white/[0.04] p-3 text-xs">
            <p className="font-semibold text-slate-100">
              {ch.title} <span className="font-normal text-slate-500">{ch.handle}</span>
            </p>
            <p className="mt-1 leading-snug text-slate-300">{ch.insights.summary}</p>
            {detailed && (
              <>
                {ch.insights.title_patterns.length > 0 && (
                  <ul className="mt-2 space-y-1">
                    {ch.insights.title_patterns.map((p) => (
                      <li key={p} className="rounded-lg bg-black/30 px-2 py-1 font-mono text-[11px] text-indigo-100">
                        {p}
                      </li>
                    ))}
                  </ul>
                )}
                {ch.examples.length > 0 && (
                  <div className="mt-2">
                    <p className="text-[11px] font-semibold text-slate-400">
                      {ch.examples.some((ex) => ex.topic_match)
                        ? 'Their winners closest to your topic:'
                        : 'No videos on your topic, so their overall best:'}
                    </p>
                    <ul className="mt-1 space-y-0.5">
                      {ch.examples.map((ex) => (
                        <li key={ex.video_id} className="flex gap-2 text-slate-300">
                          <span className="shrink-0 font-bold text-emerald-300">
                            {ex.outlier_score !== null ? `${ex.outlier_score.toFixed(1)}×` : 'new'}
                          </span>
                          <span className="truncate" title={ex.title}>
                            {ex.title}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}
          </li>
        ))}
      </ul>
      {!detailed && (
        <p className="text-[11px] text-slate-400">Style only, never their content. Full patterns under Brief &amp; research.</p>
      )}
    </section>
  );
}

export default CompetitorChannelsCard;
