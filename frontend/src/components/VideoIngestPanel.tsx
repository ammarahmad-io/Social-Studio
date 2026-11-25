import { useEffect, useState } from 'react';
import { apiFetch } from '../lib/api';
import { useStudioStore } from '../store/useStudioStore';
import type { MediaAssetItem, VideoIngestResponse } from '../types/media';

function formatBytesMb(bytes: number): string {
  if (!bytes) return '0 KB';
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function VerdictBadge({ verdict }: { verdict: VideoIngestResponse['verdict'] }) {
  if (verdict === 'good') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-semibold text-emerald-300 ring-1 ring-emerald-500/30">
        ✓ Verdict: good
      </span>
    );
  }
  if (verdict === 'no_speech') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-semibold text-amber-300 ring-1 ring-amber-500/30">
        ⚠ Verdict: no_speech
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-0.5 text-xs font-semibold text-rose-300 ring-1 ring-rose-500/30">
      ✕ Verdict: bad_transcript
    </span>
  );
}

export function VideoIngestPanel() {
  const { uploadedAssets, language, caption, setCaption, setActiveIngestion } = useStudioStore();

  const confirmedVideos: MediaAssetItem[] = uploadedAssets.filter(
    (a) => a.upload_status === 'confirmed' && a.mime_type.startsWith('video/'),
  );

  const [selectedAssetId, setSelectedAssetId] = useState<string>('');
  const [analyzing, setAnalyzing] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<VideoIngestResponse | null>(null);
  const [showTranscript, setShowTranscript] = useState(false);

  const activeVideo =
    confirmedVideos.find((v) => v.asset_id === selectedAssetId) ?? confirmedVideos[0];

  useEffect(() => {
    if (!analyzing) return;
    setElapsedSec(0);
    const timer = window.setInterval(() => {
      setElapsedSec((prev) => +(prev + 0.1).toFixed(1));
    }, 100);
    return () => window.clearInterval(timer);
  }, [analyzing]);

  if (confirmedVideos.length === 0 || !activeVideo) {
    return null;
  }

  const handleAnalyze = async () => {
    setAnalyzing(true);
    setError(null);
    try {
      const data = await apiFetch<VideoIngestResponse>('/api/ingest/video', {
        method: 'POST',
        body: JSON.stringify({
          asset_id: activeVideo.asset_id,
          post_id: activeVideo.post_id,
          language,
          user_instructions: caption.trim() || null,
        }),
      });
      setResult(data);
      if (data.post_id && data.content_brief) {
        setActiveIngestion(data.post_id, data.content_brief);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Video ingestion failed.');
    } finally {
      setAnalyzing(false);
    }
  };

  const brief = result?.content_brief;
  const tel = result?.telemetry;
  const totalSec = tel?.timings_ms?.total_ms
    ? (tel.timings_ms.total_ms / 1000).toFixed(2)
    : elapsedSec.toFixed(1);

  return (
    <section className="space-y-4 rounded-xl border border-indigo-500/30 bg-slate-900/70 p-6 shadow-lg">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold text-white">
              Stage 2 — Video AI Ingestion &amp; Quality Gate
            </h2>
            <span className="rounded-full bg-indigo-500/15 px-2 py-0.5 text-[11px] font-medium text-indigo-300 ring-1 ring-indigo-500/30">
              Workflow 2B
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            FFmpeg 16 kHz mono MP3 → Groq Whisper ({language}) → Agnes 3.0 Flash Quality Gate &amp; ContentBrief
          </p>
        </div>

        <div className="flex items-center gap-2">
          {confirmedVideos.length > 1 && (
            <select
              value={activeVideo.asset_id}
              onChange={(e) => setSelectedAssetId(e.target.value)}
              disabled={analyzing}
              className="rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
            >
              {confirmedVideos.map((v) => (
                <option key={v.asset_id} value={v.asset_id}>
                  {v.original_filename}
                </option>
              ))}
            </select>
          )}

          <button
            type="button"
            onClick={() => void handleAnalyze()}
            disabled={analyzing}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow transition hover:bg-indigo-500 disabled:cursor-wait disabled:opacity-60"
          >
            {analyzing ? (
              <>
                <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-white border-t-transparent" />
                <span>Analyzing Video… ({elapsedSec.toFixed(1)}s)</span>
              </>
            ) : (
              <span>Analyze Video ({activeVideo.original_filename})</span>
            )}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {result && tel && (
        <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/70 p-4">
          {/* Top Verdict + Telemetry Strip */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-3">
            <div className="flex flex-wrap items-center gap-2">
              <VerdictBadge verdict={result.verdict} />
              <span className="text-xs text-slate-300">{result.verdict_reason}</span>
            </div>
            <span className="text-xs font-mono text-slate-400">Total: {totalSec}s</span>
          </div>

          <div className="flex flex-wrap gap-2 text-[11px]">
            <span className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-slate-300">
              ASR: <strong className="text-white">{tel.asr_model_used}</strong>
            </span>
            <span className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-slate-300">
              Retries: <strong className="text-white">{tel.retry_count}</strong>
            </span>
            <span className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-slate-300">
              Audio MP3: <strong className="text-white">{formatBytesMb(tel.audio_size_bytes)}</strong> ({tel.chunk_count} chunk{tel.chunk_count === 1 ? '' : 's'})
            </span>
            <span
              className={`rounded-md border px-2.5 py-1 ${
                tel.llm_provider === 'groq_fallback'
                  ? 'border-amber-500/30 bg-amber-500/10 text-amber-200'
                  : 'border-indigo-500/30 bg-indigo-500/10 text-indigo-200'
              }`}
              title={tel.fallback_reason ?? 'Primary LLM succeeded'}
            >
              LLM:{' '}
              <strong>
                {tel.llm_provider} ({tel.llm_model})
              </strong>
              {tel.fallback_triggered ? ' · Failover active' : ''}
            </span>
          </div>

          {/* User Action Prompt when verdict === no_speech */}
          {result.user_action_required && (
            <div className="space-y-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
              <p className="font-medium">{result.user_action_required}</p>
              <button
                type="button"
                onClick={() =>
                  setCaption(
                    'Silent / B-roll video: [Describe in 1 line what happens visually in this clip]',
                  )
                }
                className="rounded-md bg-amber-500/20 px-2.5 py-1 text-[11px] font-medium text-amber-100 hover:bg-amber-500/30"
              >
                Prefill Thoughts Box with B-Roll Note
              </button>
            </div>
          )}

          {/* Parsed ContentBrief Preview */}
          {brief && (
            <div className="space-y-4 pt-1">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Core Thesis
                  </span>
                  <span className="rounded-full bg-indigo-500/15 px-2.5 py-0.5 text-[11px] font-medium text-indigo-300">
                    Niche: {brief.niche_category}
                  </span>
                  <span className="rounded-full bg-sky-500/15 px-2.5 py-0.5 text-[11px] font-medium text-sky-300">
                    Tone: {brief.tone}
                  </span>
                  <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-[11px] text-slate-300">
                    Audience: {brief.target_audience}
                  </span>
                </div>
                <p className="rounded-lg border border-slate-800/90 bg-slate-900/70 p-3 text-sm leading-relaxed text-slate-100">
                  {brief.core_thesis}
                </p>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {/* Detected Hooks */}
                <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
                  <h3 className="text-xs font-semibold text-indigo-300">
                    Detected Hooks ({brief.detected_hooks.length})
                  </h3>
                  {brief.detected_hooks.length === 0 ? (
                    <p className="text-xs text-slate-500">No explicit hooks detected.</p>
                  ) : (
                    <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                      {brief.detected_hooks.map((hook, idx) => (
                        <li key={idx}>{hook}</li>
                      ))}
                    </ul>
                  )}
                </div>

                {/* Key Takeaways */}
                <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
                  <h3 className="text-xs font-semibold text-emerald-300">
                    Key Takeaways ({brief.key_points.length})
                  </h3>
                  <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                    {brief.key_points.map((pt, idx) => (
                      <li key={idx}>{pt}</li>
                    ))}
                  </ul>
                </div>
              </div>

              {/* Chapters */}
              {brief.chapters.length > 0 && (
                <div className="space-y-2 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
                  <h3 className="text-xs font-semibold text-slate-300">
                    Chronological Chapters ({brief.chapters.length})
                  </h3>
                  <ul className="space-y-1.5">
                    {brief.chapters.map((ch, idx) => (
                      <li
                        key={idx}
                        className="flex flex-col gap-1 rounded-md border border-slate-800/60 bg-slate-950/60 px-2.5 py-1.5 text-xs sm:flex-row sm:items-center"
                      >
                        <span className="w-fit rounded bg-indigo-500/20 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-indigo-300">
                          {ch.timestamp}
                        </span>
                        <span className="font-medium text-white">{ch.title}</span>
                        <span className="text-slate-400 sm:ml-auto">{ch.summary}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Candidate Keywords */}
              {brief.candidate_keywords.length > 0 && (
                <div className="space-y-1.5">
                  <h3 className="text-xs font-semibold text-slate-400">
                    Candidate SEO Keywords
                  </h3>
                  <div className="flex flex-wrap gap-1.5">
                    {brief.candidate_keywords.map((kw, idx) => (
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

              {/* Expandable Raw Transcript Accordion */}
              <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3">
                <button
                  type="button"
                  onClick={() => setShowTranscript((prev) => !prev)}
                  className="flex w-full items-center justify-between text-left text-xs font-medium text-slate-300 hover:text-white"
                >
                  <span>Cleaned Transcript ({brief.transcript_text.length} chars)</span>
                  <span className="text-slate-500">
                    {showTranscript ? '▴ Hide transcript' : '▾ View transcript'}
                  </span>
                </button>
                {showTranscript && (
                  <pre className="mt-2 max-h-56 overflow-y-auto whitespace-pre-wrap rounded-md bg-slate-950 p-3 font-sans text-xs leading-relaxed text-slate-300">
                    {brief.transcript_text}
                  </pre>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

export default VideoIngestPanel;
