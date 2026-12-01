import type { ContentBrief, ResearchContext, ResearchTelemetry } from '../../types/media';
import { CompetitorChannelsCard } from './CompetitorChannelsCard';
import { CompetitorLinksCard } from './CompetitorLinksCard';

interface ContextInspectorDrawerProps {
  open: boolean;
  onClose: () => void;
  contentBrief: ContentBrief | null;
  researchContext: ResearchContext | null;
  researchTelemetry: ResearchTelemetry | null;
}

export function ContextInspectorDrawer({
  open,
  onClose,
  contentBrief,
  researchContext,
  researchTelemetry,
}: ContextInspectorDrawerProps) {
  if (!open) return null;

  const titleFormulas = researchContext?.title_formulas ?? [];
  const descStructure = researchContext?.description_structure ?? [];
  const hashtagStrategy = researchContext?.hashtag_and_tag_strategy ?? [];
  const hooksAndCta = researchContext?.hook_and_cta_patterns ?? [];
  const thingsToAvoid = researchContext?.things_to_avoid ?? [];
  const competitorTakeaways = researchContext?.competitor_structural_takeaways ?? [];
  const referenceChecks = researchContext?.reference_checks ?? [];
  const competitorChannels = researchContext?.competitor_channels ?? [];

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-[#120f26]/45 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-xl flex-col border-l border-white/10 bg-gradient-to-b from-[#1c1838] to-[#120f24] sm:rounded-l-[2rem] shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
          <div>
            <h2 className="text-base font-semibold text-white">
              Content brief &amp; research
            </h2>
            <p className="text-xs text-slate-400">
              What the AI understood about your media, and the platform playbook it followed.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-800 px-2.5 py-1 text-xs text-slate-400 hover:border-slate-700 hover:text-white"
          >
            ✕
          </button>
        </div>

        <div className="flex-1 space-y-6 overflow-y-auto p-6">
          {/* ContentBrief Section */}
          <section className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/70 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-indigo-300">
                Stage 2 · ContentBrief (Factual Source of Truth)
              </h3>
              {contentBrief?.niche_category && (
                <span className="rounded-full bg-indigo-500/15 px-2.5 py-0.5 text-[11px] text-indigo-200 ring-1 ring-indigo-500/30">
                  {contentBrief.niche_category}
                </span>
              )}
            </div>

            {!contentBrief ? (
              <p className="text-xs text-slate-500">No ContentBrief available for this post.</p>
            ) : (
              <div className="space-y-3 text-xs text-slate-200">
                <div>
                  <span className="font-semibold text-slate-400">Core Thesis:</span>
                  <p className="mt-1 leading-relaxed text-slate-100">{contentBrief.core_thesis}</p>
                </div>

                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2">
                    <span className="text-slate-400">Audience: </span>
                    <span className="text-slate-200">{contentBrief.target_audience}</span>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2">
                    <span className="text-slate-400">Tone: </span>
                    <span className="text-slate-200">{contentBrief.tone}</span>
                  </div>
                </div>

                {contentBrief.detected_hooks?.length > 0 && (
                  <div>
                    <span className="font-semibold text-emerald-300">Detected Hooks:</span>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-200">
                      {contentBrief.detected_hooks.map((h, i) => (
                        <li key={i}>{h}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {contentBrief.key_points?.length > 0 && (
                  <div>
                    <span className="font-semibold text-sky-300">Key Takeaways:</span>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-200">
                      {contentBrief.key_points.map((pt, i) => (
                        <li key={i}>{pt}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {(contentBrief.transcript_text || contentBrief.ocr_text) && (
                  <details className="rounded-lg border border-slate-800 bg-slate-900/50 p-2.5">
                    <summary className="cursor-pointer font-medium text-slate-300 hover:text-white">
                      {contentBrief.ocr_text ? 'OCR & Transcript Text' : 'Cleaned Transcript'}
                    </summary>
                    <p className="mt-2 whitespace-pre-wrap text-[11px] leading-relaxed text-slate-300">
                      {contentBrief.transcript_text || contentBrief.ocr_text}
                    </p>
                  </details>
                )}
              </div>
            )}
          </section>

          {/* Stage 3A Playbook Section */}
          <section className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/70 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-sky-300">
                Stage 3A · SEO &amp; Packaging Playbook
              </h3>
              <div className="flex flex-wrap items-center gap-1.5">
                {researchTelemetry?.niche_bucket && (
                  <span className="rounded-md border border-slate-700 bg-slate-900 px-2 py-0.5 font-mono text-[10px] text-slate-300">
                    bucket: {researchTelemetry.niche_bucket}
                  </span>
                )}
                {researchTelemetry?.cache_hit && (
                  <span className="rounded-md border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                    7-Day Cache Hit
                  </span>
                )}
              </div>
            </div>

            {!researchContext ? (
              <p className="text-xs text-slate-500">No Stage 3A Playbook recorded for this post.</p>
            ) : (
              <div className="space-y-3 text-xs">
                {titleFormulas.length > 0 && (
                  <div>
                    <h4 className="font-semibold text-emerald-300">Title Formulas</h4>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-200">
                      {titleFormulas.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {descStructure.length > 0 && (
                  <div>
                    <h4 className="font-semibold text-sky-300">Description &amp; Caption Structure</h4>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-200">
                      {descStructure.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {hashtagStrategy.length > 0 && (
                  <div>
                    <h4 className="font-semibold text-indigo-300">Hashtag &amp; Tag Strategy</h4>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-200">
                      {hashtagStrategy.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {hooksAndCta.length > 0 && (
                  <div>
                    <h4 className="font-semibold text-violet-300">Hook &amp; CTA Patterns</h4>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-200">
                      {hooksAndCta.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {thingsToAvoid.length > 0 && (
                  <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3">
                    <h4 className="font-semibold text-rose-300">Things to Avoid</h4>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-rose-100/90">
                      {thingsToAvoid.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {competitorChannels.length > 0 && (
                  <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3">
                    <CompetitorChannelsCard channels={competitorChannels} detailed />
                  </div>
                )}

                {referenceChecks.length > 0 && (
                  <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3">
                    <CompetitorLinksCard checks={referenceChecks} takeawayCount={competitorTakeaways.length} bare />
                  </div>
                )}

                {competitorTakeaways.length > 0 && (
                  <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3">
                    <h4 className="font-semibold text-amber-300">Competitor Structural Takeaways</h4>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-amber-100/90">
                      {competitorTakeaways.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}

export default ContextInspectorDrawer;
