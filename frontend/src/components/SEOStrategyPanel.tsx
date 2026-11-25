import { useEffect, useState } from 'react';
import { apiFetch } from '../lib/api';
import { useStudioStore, type PlatformDraft } from '../store/useStudioStore';
import type { SEOGenerateResponse, SEOTargetResult } from '../types/media';

function ScoreBadge({ score, passed }: { score: number; passed: boolean }) {
  const color =
    passed && score >= 85
      ? 'bg-emerald-500/15 text-emerald-300 ring-emerald-500/30'
      : score >= 70
        ? 'bg-amber-500/15 text-amber-300 ring-amber-500/30'
        : 'bg-rose-500/15 text-rose-300 ring-rose-500/30';
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${color}`}>
      {passed ? '✓' : '⚠'} SEO Score: {score}/100
    </span>
  );
}

function TargetSummaryCard({
  item,
  onSelectTab,
}: {
  item: SEOTargetResult;
  onSelectTab: (specKey: string) => void;
}) {
  const meta = item.generated_metadata || {};
  const pinnedComment =
    typeof meta.pinned_comment === 'string'
      ? meta.pinned_comment
      : typeof meta.first_comment === 'string'
        ? meta.first_comment
        : null;
  const coverIdea = typeof meta.cover_text_idea === 'string' ? meta.cover_text_idea : null;
  const thumbIdeas = Array.isArray(meta.thumbnail_text_ideas)
    ? (meta.thumbnail_text_ideas as string[])
    : [];
  const ytTags = Array.isArray(meta.tags) ? (meta.tags as string[]) : [];

  return (
    <div className="space-y-3 rounded-lg border border-slate-800 bg-slate-950/70 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onSelectTab(item.spec_key)}
            className="text-sm font-semibold text-white hover:text-indigo-300"
          >
            {item.label}
          </button>
          <ScoreBadge score={item.seo_score} passed={item.passed} />
          <span className="rounded-md border border-slate-800 bg-slate-900 px-2 py-0.5 text-[11px] text-slate-300">
            Revisions: <strong className="text-white">{item.revision_count}</strong>
          </span>
          <span
            className={`rounded-md border px-2 py-0.5 text-[11px] ${
              item.deterministic_violations.length === 0
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                : 'border-rose-500/30 bg-rose-500/10 text-rose-300'
            }`}
          >
            {item.deterministic_violations.length === 0
              ? '✓ All platform limits passed'
              : `✕ ${item.deterministic_violations.length} limit issue(s)`}
          </span>
        </div>
        <span className="font-mono text-[11px] text-slate-400">
          {item.telemetry.llm_provider} ·{' '}
          {item.telemetry.timings_ms?.total_ms
            ? `${(item.telemetry.timings_ms.total_ms / 1000).toFixed(1)}s`
            : ''}
        </span>
      </div>

      {item.critic_strengths.length > 0 && (
        <ul className="list-disc space-y-0.5 pl-4 text-xs text-slate-300">
          {item.critic_strengths.map((s, idx) => (
            <li key={idx}>{s}</li>
          ))}
        </ul>
      )}

      {item.deterministic_violations.length > 0 && (
        <ul className="list-disc space-y-0.5 rounded-md border border-rose-500/30 bg-rose-500/10 p-2.5 pl-6 text-xs text-rose-300">
          {item.deterministic_violations.map((v, idx) => (
            <li key={idx}>{v}</li>
          ))}
        </ul>
      )}

      {(pinnedComment || coverIdea || thumbIdeas.length > 0 || ytTags.length > 0) && (
        <div className="space-y-2 rounded-md border border-slate-800/80 bg-slate-900/50 p-3 text-xs">
          {pinnedComment && (
            <p className="text-slate-200">
              <span className="font-semibold text-indigo-300">Pinned / First Comment: </span>
              {pinnedComment}
            </p>
          )}
          {coverIdea && (
            <p className="text-slate-200">
              <span className="font-semibold text-sky-300">Cover Text Idea: </span>
              {coverIdea}
            </p>
          )}
          {thumbIdeas.length > 0 && (
            <p className="text-slate-200">
              <span className="font-semibold text-sky-300">Thumbnail Text Ideas: </span>
              {thumbIdeas.join(' · ')}
            </p>
          )}
          {ytTags.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              <span className="font-semibold text-slate-400">YouTube Tags:</span>
              {ytTags.map((t, idx) => (
                <span
                  key={idx}
                  className="rounded border border-slate-800 bg-slate-950 px-1.5 py-0.5 text-[11px] text-slate-300"
                >
                  {t}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function SEOStrategyPanel() {
  const {
    activePostId,
    latestContentBrief,
    selectedPlacements,
    caption,
    applyGeneratedDrafts,
    setActivePlacementTab,
  } = useStudioStore();

  const [generating, setGenerating] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SEOGenerateResponse | null>(null);

  useEffect(() => {
    if (!generating) return;
    setElapsedSec(0);
    const timer = window.setInterval(() => {
      setElapsedSec((prev) => +(prev + 0.1).toFixed(1));
    }, 100);
    return () => window.clearInterval(timer);
  }, [generating]);

  useEffect(() => {
    setResult(null);
    setError(null);
  }, [activePostId]);

  if (!activePostId || !latestContentBrief) {
    return null;
  }

  const handleGenerate = async () => {
    if (selectedPlacements.length === 0) {
      setError('Select at least one Target Placement on the right before generating SEO.');
      return;
    }
    setGenerating(true);
    setError(null);
    try {
      const data = await apiFetch<SEOGenerateResponse>('/api/strategy/generate', {
        method: 'POST',
        body: JSON.stringify({
          post_id: activePostId,
          target_placements: selectedPlacements,
          user_instructions: caption.trim() || null,
        }),
      });
      setResult(data);

      // Automatically populate the Per-Platform Copy & SEO Output editor below
      const draftsToApply: Record<string, PlatformDraft> = {};
      for (const [specKey, target] of Object.entries(data.targets)) {
        draftsToApply[specKey] = {
          title: target.editor_fields.title || '',
          caption: target.editor_fields.caption || '',
          hashtags: target.editor_fields.hashtags || '',
        };
      }
      applyGeneratedDrafts(draftsToApply);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'SEO generation failed.');
    } finally {
      setGenerating(false);
    }
  };

  const targetEntries = result ? Object.values(result.targets) : [];

  return (
    <section className="space-y-4 rounded-xl border border-violet-500/30 bg-slate-900/70 p-6 shadow-lg">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold text-white">
              Stage 3B — Spec-Driven SEO Strategist &amp; Hybrid Critic
            </h2>
            <span className="rounded-full bg-violet-500/15 px-2 py-0.5 text-[11px] font-medium text-violet-300 ring-1 ring-violet-500/30">
              Workflow 3B
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            ContentBrief + ResearchContext → Platform Pydantic Schema → Python Hard-Limit Checks + Agnes Critic Loop (max 2 revisions) → Auto-fills editor below
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleGenerate()}
          disabled={generating || selectedPlacements.length === 0}
          className="inline-flex items-center gap-2 self-start rounded-lg bg-violet-600 px-4 py-2 text-xs font-semibold text-white shadow transition hover:bg-violet-500 disabled:cursor-wait disabled:opacity-60 sm:self-auto"
        >
          {generating ? (
            <>
              <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-white border-t-transparent" />
              <span>Generating SEO… ({elapsedSec.toFixed(1)}s)</span>
            </>
          ) : (
            <span>
              Generate SEO ({selectedPlacements.length} placement{selectedPlacements.length === 1 ? '' : 's'})
            </span>
          )}
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {result && targetEntries.length > 0 && (
        <div className="space-y-3">
          <div className="flex items-center justify-between text-xs text-emerald-300">
            <span>✓ Generated &amp; saved to Neon PostTargets — Per-Platform Editor below has been populated.</span>
            <span className="font-mono text-slate-400">
              Total: {(result.total_ms / 1000).toFixed(2)}s
            </span>
          </div>
          {targetEntries.map((item) => (
            <TargetSummaryCard
              key={item.spec_key}
              item={item}
              onSelectTab={(specKey) => setActivePlacementTab(specKey)}
            />
          ))}
        </div>
      )}
    </section>
  );
}

export default SEOStrategyPanel;
