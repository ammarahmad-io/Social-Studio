import { useEffect, useState } from 'react';
import { apiFetch } from '../lib/api';
import { useStudioStore } from '../store/useStudioStore';
import type { WebResearchResponse } from '../types/media';

export function ResearchPanel() {
  const {
    activePostId,
    latestContentBrief,
    selectedPlacements,
    caption,
    competitorRefs,
  } = useStudioStore();

  const [running, setRunning] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<WebResearchResponse | null>(null);
  const [showSources, setShowSources] = useState(false);

  useEffect(() => {
    if (!running) return;
    setElapsedSec(0);
    const timer = window.setInterval(() => {
      setElapsedSec((prev) => +(prev + 0.1).toFixed(1));
    }, 100);
    return () => window.clearInterval(timer);
  }, [running]);

  // Reset displayed playbook if user ingests a brand new post
  useEffect(() => {
    setResult(null);
    setError(null);
  }, [activePostId]);

  if (!activePostId || !latestContentBrief) {
    return null;
  }

  const handleRunResearch = async (forceRefresh = false) => {
    setRunning(true);
    setRefreshing(forceRefresh);
    setError(null);
    try {
      const data = await apiFetch<WebResearchResponse>('/api/research/run', {
        method: 'POST',
        body: JSON.stringify({
          post_id: activePostId,
          target_placements: selectedPlacements,
          user_instructions: caption.trim() || null,
          competitor_refs: competitorRefs,
          force_refresh: forceRefresh,
        }),
      });
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'SEO playbook research failed.');
    } finally {
      setRunning(false);
      setRefreshing(false);
    }
  };

  const ctx = result?.research_context;
  const tel = result?.telemetry;
  const totalSec = tel?.timings_ms?.total_ms !== undefined
    ? (tel.timings_ms.total_ms / 1000).toFixed(2)
    : elapsedSec.toFixed(1);

  const titleFormulas = ctx?.title_formulas ?? [];
  const descriptionStructure = ctx?.description_structure ?? [];
  const hashtagStrategy = ctx?.hashtag_and_tag_strategy ?? [];
  const hookAndCta = ctx?.hook_and_cta_patterns ?? [];
  const thingsToAvoid = ctx?.things_to_avoid ?? [];
  const competitorTakeaways = ctx?.competitor_structural_takeaways ?? [];
  const sources = ctx?.sources ?? [];

  const cacheExpiryTooltip = tel?.cache_expires_at
    ? `Cached playbook expires ${new Date(tel.cache_expires_at).toLocaleString()}`
    : 'Cached for 7 days in Neon';

  return (
    <section className="space-y-4 rounded-xl border border-sky-500/30 bg-slate-900/70 p-6 shadow-lg">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold text-white">
              Stage 3A — Platform SEO &amp; Packaging Playbook
            </h2>
            <span className="rounded-full bg-sky-500/15 px-2 py-0.5 text-[11px] font-medium text-sky-300 ring-1 ring-sky-500/30">
              Workflow 3A
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Query Planner → Wigolo / Tavily (7-Day Cache)
            {competitorRefs.length > 0 ? ` + ${competitorRefs.length} Reference URL(s)` : ''} → Writing Playbook Synthesizer
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start sm:self-auto">
          <button
            type="button"
            onClick={() => void handleRunResearch(false)}
            disabled={running}
            className="inline-flex items-center gap-2 rounded-lg bg-sky-600 px-4 py-2 text-xs font-semibold text-white shadow transition hover:bg-sky-500 disabled:cursor-wait disabled:opacity-60"
          >
            {running && !refreshing ? (
              <>
                <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-white border-t-transparent" />
                <span>Building Playbook… ({elapsedSec.toFixed(1)}s)</span>
              </>
            ) : (
              <span>Run SEO Playbook Search</span>
            )}
          </button>

          <button
            type="button"
            onClick={() => void handleRunResearch(true)}
            disabled={running}
            title="Bypass the 7-day cache and run a fresh live search"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-xs font-medium text-slate-200 transition hover:border-sky-500/50 hover:text-white disabled:cursor-wait disabled:opacity-60"
          >
            {running && refreshing ? (
              <>
                <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-slate-300 border-t-transparent" />
                <span>Refreshing… ({elapsedSec.toFixed(1)}s)</span>
              </>
            ) : (
              <span>Force Refresh</span>
            )}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {result && ctx && tel && (
        <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/70 p-4">
          {/* Telemetry Strip */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-3">
            <div className="flex flex-wrap gap-2 text-[11px]">
              {tel.cache_hit && (
                <span
                  className="rounded-md border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 font-semibold text-emerald-300"
                  title={cacheExpiryTooltip}
                >
                  Cache Hit · 0ms / 0 Credits
                </span>
              )}
              <span
                className={`rounded-md border px-2.5 py-1 ${
                  tel.fallback_triggered
                    ? 'border-amber-500/30 bg-amber-500/10 text-amber-200'
                    : 'border-sky-500/30 bg-sky-500/10 text-sky-200'
                }`}
                title={
                  tel.cache_hit && tel.original_provider
                    ? `Originally fetched via ${tel.original_provider}. ${cacheExpiryTooltip}`
                    : tel.fallback_reason ?? 'Primary search provider used'
                }
              >
                Provider: <strong>{tel.search_provider_used}</strong>
                {tel.cache_hit && tel.original_provider ? ` (${tel.original_provider})` : ''}
                {tel.fallback_triggered ? ' · Fallback' : ''}
              </span>
              <span className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-slate-300">
                Queries: <strong className="text-white">{tel.queries_run}</strong>
              </span>
              <span className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-slate-300">
                Sources: <strong className="text-white">{tel.sources_found}</strong>
              </span>
              <span className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-slate-300">
                URLs Fetched: <strong className="text-white">{tel.urls_fetched}</strong>
              </span>
              <span className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-slate-300">
                LLM: <strong className="text-white">{tel.llm_provider}</strong>
              </span>
            </div>
            <span className="font-mono text-xs text-slate-400">Total: {totalSec}s</span>
          </div>

          {tel.fallback_triggered && tel.fallback_reason && (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
              {tel.fallback_reason}
            </div>
          )}

          {/* Planned Keyword Queries */}
          {result.planned_queries.length > 0 && (
            <div className="space-y-1.5">
              <h3 className="text-xs font-semibold text-slate-400">
                {tel.cache_hit ? 'Cached Playbook Queries' : 'Planned Playbook Queries'}
              </h3>
              <div className="flex flex-wrap gap-1.5">
                {result.planned_queries.map((q, idx) => (
                  <span
                    key={idx}
                    className="rounded-md border border-sky-500/20 bg-sky-500/10 px-2.5 py-1 text-xs text-sky-200"
                  >
                    🔍 {q}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Core Packaging Cards Grid */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {/* Title Formulas */}
            <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
              <h3 className="text-xs font-semibold text-emerald-300">
                Title Formulas ({titleFormulas.length})
              </h3>
              {titleFormulas.length === 0 ? (
                <p className="text-xs text-slate-500">No title formulas synthesized.</p>
              ) : (
                <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                  {titleFormulas.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              )}
            </div>

            {/* Description & Caption Structure */}
            <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
              <h3 className="text-xs font-semibold text-sky-300">
                Description &amp; Caption Structure ({descriptionStructure.length})
              </h3>
              {descriptionStructure.length === 0 ? (
                <p className="text-xs text-slate-500">No description structure rules synthesized.</p>
              ) : (
                <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                  {descriptionStructure.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              )}
            </div>

            {/* Hashtag & Tag Strategy */}
            <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
              <h3 className="text-xs font-semibold text-indigo-300">
                Hashtag &amp; Tag Strategy ({hashtagStrategy.length})
              </h3>
              {hashtagStrategy.length === 0 ? (
                <p className="text-xs text-slate-500">No hashtag strategy synthesized.</p>
              ) : (
                <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                  {hashtagStrategy.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              )}
            </div>

            {/* Hook & CTA Patterns */}
            <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
              <h3 className="text-xs font-semibold text-violet-300">
                Hook &amp; CTA Patterns ({hookAndCta.length})
              </h3>
              {hookAndCta.length === 0 ? (
                <p className="text-xs text-slate-500">No hook or CTA patterns synthesized.</p>
              ) : (
                <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                  {hookAndCta.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {/* Things to Avoid (amber/rose accented card) */}
          {thingsToAvoid.length > 0 && (
            <div className="space-y-1.5 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3">
              <h3 className="text-xs font-semibold text-rose-300">
                Things to Avoid ({thingsToAvoid.length})
              </h3>
              <ul className="list-disc space-y-1 pl-4 text-xs text-rose-100/90">
                {thingsToAvoid.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Competitor Structural Takeaways (only shown when non-empty) */}
          {competitorTakeaways.length > 0 && (
            <div className="space-y-1.5 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3">
              <h3 className="text-xs font-semibold text-amber-300">
                Competitor Structural Takeaways ({competitorTakeaways.length})
              </h3>
              <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                {competitorTakeaways.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Expandable Verified Source URLs */}
          {sources.length > 0 && (
            <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3">
              <button
                type="button"
                onClick={() => setShowSources((prev) => !prev)}
                className="flex w-full items-center justify-between text-left text-xs font-medium text-slate-300 hover:text-white"
              >
                <span>Verified Sources ({sources.length})</span>
                <span className="text-slate-500">
                  {showSources ? '▴ Hide sources' : '▾ View sources'}
                </span>
              </button>
              {showSources && (
                <ul className="mt-2.5 space-y-2">
                  {sources.map((src, idx) => (
                    <li
                      key={`${src.url}-${idx}`}
                      className="rounded-md border border-slate-800/80 bg-slate-950/70 p-2.5 text-xs"
                    >
                      <a
                        href={src.url}
                        target="_blank"
                        rel="noreferrer"
                        className="font-medium text-sky-400 hover:underline"
                      >
                        {src.title || src.url}
                      </a>
                      <p className="mt-0.5 truncate text-[11px] text-slate-500">{src.url}</p>
                      {src.snippet && (
                        <p className="mt-1 text-slate-300">{src.snippet}</p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

export default ResearchPanel;
