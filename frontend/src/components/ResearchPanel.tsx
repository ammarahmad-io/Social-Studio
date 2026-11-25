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
    searchSettings,
  } = useStudioStore();

  const [running, setRunning] = useState(false);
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

  // Reset displayed research if user ingests a brand new post
  useEffect(() => {
    setResult(null);
    setError(null);
  }, [activePostId]);

  if (!activePostId || !latestContentBrief) {
    return null;
  }

  const handleRunResearch = async () => {
    setRunning(true);
    setError(null);
    try {
      const data = await apiFetch<WebResearchResponse>('/api/research/run', {
        method: 'POST',
        body: JSON.stringify({
          post_id: activePostId,
          target_placements: selectedPlacements,
          user_instructions: caption.trim() || null,
          competitor_refs: competitorRefs,
        }),
      });
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Web research failed.');
    } finally {
      setRunning(false);
    }
  };

  const ctx = result?.research_context;
  const tel = result?.telemetry;
  const totalSec = tel?.timings_ms?.total_ms
    ? (tel.timings_ms.total_ms / 1000).toFixed(2)
    : elapsedSec.toFixed(1);

  const preferredLabel =
    searchSettings?.preferred_provider === 'tavily'
      ? 'Tavily Cloud'
      : searchSettings?.preferred_provider === 'off'
        ? 'Off'
        : 'Wigolo Local';

  return (
    <section className="space-y-4 rounded-xl border border-sky-500/30 bg-slate-900/70 p-6 shadow-lg">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold text-white">
              Stage 3A — Live Web Research &amp; Trend Grounding
            </h2>
            <span className="rounded-full bg-sky-500/15 px-2 py-0.5 text-[11px] font-medium text-sky-300 ring-1 ring-sky-500/30">
              Workflow 3A
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Query Planner → {preferredLabel} Search{competitorRefs.length > 0 ? ` + ${competitorRefs.length} Reference URL(s)` : ''} → Research Synthesizer
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleRunResearch()}
          disabled={running}
          className="inline-flex items-center gap-2 self-start rounded-lg bg-sky-600 px-4 py-2 text-xs font-semibold text-white shadow transition hover:bg-sky-500 disabled:cursor-wait disabled:opacity-60 sm:self-auto"
        >
          {running ? (
            <>
              <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-white border-t-transparent" />
              <span>Researching… ({elapsedSec.toFixed(1)}s)</span>
            </>
          ) : (
            <span>Run Web Research</span>
          )}
        </button>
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
              <span
                className={`rounded-md border px-2.5 py-1 ${
                  tel.fallback_triggered
                    ? 'border-amber-500/30 bg-amber-500/10 text-amber-200'
                    : 'border-sky-500/30 bg-sky-500/10 text-sky-200'
                }`}
                title={tel.fallback_reason ?? 'Primary search provider used'}
              >
                Search: <strong>{tel.search_provider_used}</strong>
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
              <h3 className="text-xs font-semibold text-slate-400">Planned Keyword Queries</h3>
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

          {/* Fresh Facts & Winning Angles */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
              <h3 className="text-xs font-semibold text-emerald-300">
                Fresh Facts ({ctx.fresh_facts.length})
              </h3>
              {ctx.fresh_facts.length === 0 ? (
                <p className="text-xs text-slate-500">No fresh facts synthesized.</p>
              ) : (
                <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                  {ctx.fresh_facts.map((fact, idx) => (
                    <li key={idx}>{fact}</li>
                  ))}
                </ul>
              )}
            </div>

            <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
              <h3 className="text-xs font-semibold text-indigo-300">
                Winning Angles &amp; Hooks ({ctx.winning_angles_and_hooks.length})
              </h3>
              {ctx.winning_angles_and_hooks.length === 0 ? (
                <p className="text-xs text-slate-500">No angles synthesized.</p>
              ) : (
                <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                  {ctx.winning_angles_and_hooks.map((angle, idx) => (
                    <li key={idx}>{angle}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {/* Platform Best Practices */}
          {ctx.platform_best_practices.length > 0 && (
            <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
              <h3 className="text-xs font-semibold text-sky-300">
                Platform Best Practices ({ctx.platform_best_practices.length})
              </h3>
              <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                {ctx.platform_best_practices.map((tip, idx) => (
                  <li key={idx}>{tip}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Competitor Takeaways */}
          {ctx.competitor_takeaways.length > 0 && (
            <div className="space-y-1.5 rounded-lg border border-amber-500/20 bg-amber-500/5 p-3">
              <h3 className="text-xs font-semibold text-amber-300">
                Competitor URL Takeaways ({ctx.competitor_takeaways.length})
              </h3>
              <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                {ctx.competitor_takeaways.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Trending Keywords (no # prefix) */}
          {ctx.trending_keywords.length > 0 && (
            <div className="space-y-1.5">
              <h3 className="text-xs font-semibold text-slate-400">Trending SEO Keywords</h3>
              <div className="flex flex-wrap gap-1.5">
                {ctx.trending_keywords.map((kw, idx) => (
                  <span
                    key={idx}
                    className="rounded-md border border-slate-800 bg-slate-900 px-2 py-0.5 text-xs text-slate-200"
                  >
                    {kw.replace(/^#+/, '').trim()}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Expandable Verified Source URLs */}
          {ctx.sources.length > 0 && (
            <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3">
              <button
                type="button"
                onClick={() => setShowSources((prev) => !prev)}
                className="flex w-full items-center justify-between text-left text-xs font-medium text-slate-300 hover:text-white"
              >
                <span>Verified Sources ({ctx.sources.length})</span>
                <span className="text-slate-500">
                  {showSources ? '▴ Hide sources' : '▾ View sources'}
                </span>
              </button>
              {showSources && (
                <ul className="mt-2.5 space-y-2">
                  {ctx.sources.map((src, idx) => (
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
