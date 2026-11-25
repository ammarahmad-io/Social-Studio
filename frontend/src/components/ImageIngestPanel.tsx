import { useEffect, useState } from 'react';
import { apiFetch } from '../lib/api';
import { useStudioStore } from '../store/useStudioStore';
import type { ImageIngestResponse, MediaAssetItem } from '../types/media';

function formatBytesKb(bytes: number): string {
  if (!bytes) return '0 KB';
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export function ImageIngestPanel() {
  const { uploadedAssets, language, caption, setActiveIngestion } = useStudioStore();

  const confirmedImages: MediaAssetItem[] = uploadedAssets.filter(
    (a) => a.upload_status === 'confirmed' && a.mime_type.startsWith('image/'),
  );

  // Track custom slide order by asset_id while automatically syncing newly added/deleted images
  const [orderedIds, setOrderedIds] = useState<string[]>([]);
  const [analyzing, setAnalyzing] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ImageIngestResponse | null>(null);
  const [showOcr, setShowOcr] = useState(false);

  useEffect(() => {
    const currentIds = confirmedImages.map((img) => img.asset_id);
    setOrderedIds((prev) => {
      const kept = prev.filter((id) => currentIds.includes(id));
      const added = currentIds.filter((id) => !kept.includes(id));
      return [...kept, ...added];
    });
  }, [uploadedAssets]);

  useEffect(() => {
    if (!analyzing) return;
    setElapsedSec(0);
    const timer = window.setInterval(() => {
      setElapsedSec((prev) => +(prev + 0.1).toFixed(1));
    }, 100);
    return () => window.clearInterval(timer);
  }, [analyzing]);

  if (confirmedImages.length === 0) {
    return null;
  }

  const imageById = new Map(confirmedImages.map((img) => [img.asset_id, img]));
  const orderedSlides: MediaAssetItem[] = orderedIds
    .map((id) => imageById.get(id))
    .filter((img): img is MediaAssetItem => Boolean(img));

  const moveSlide = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= orderedSlides.length) return;
    const next = orderedSlides.map((s) => s.asset_id);
    [next[index], next[target]] = [next[target], next[index]];
    setOrderedIds(next);
  };

  const handleAnalyze = async () => {
    if (orderedSlides.length === 0) return;
    setAnalyzing(true);
    setError(null);
    try {
      const data = await apiFetch<ImageIngestResponse>('/api/ingest/images', {
        method: 'POST',
        body: JSON.stringify({
          asset_ids: orderedSlides.map((s) => s.asset_id),
          post_id: orderedSlides.find((s) => s.post_id)?.post_id ?? null,
          language,
          user_instructions: caption.trim() || null,
        }),
      });
      setResult(data);
      if (data.post_id && data.content_brief) {
        setActiveIngestion(data.post_id, data.content_brief);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Image ingestion failed.');
    } finally {
      setAnalyzing(false);
    }
  };

  const brief = result?.content_brief;
  const tel = result?.telemetry;
  const totalSec = tel?.timings_ms?.total_ms
    ? (tel.timings_ms.total_ms / 1000).toFixed(2)
    : elapsedSec.toFixed(1);

  const buttonLabel =
    orderedSlides.length > 1
      ? `Analyze Carousel (${orderedSlides.length} slides)`
      : 'Analyze Image';

  return (
    <section className="space-y-4 rounded-xl border border-emerald-500/30 bg-slate-900/70 p-6 shadow-lg">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold text-white">
              Stage 2 — Image &amp; Carousel AI Ingestion
            </h2>
            <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-300 ring-1 ring-emerald-500/30">
              Workflow 2A
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Pillow 1280px JPEG Prep → {orderedSlides.length <= 3 ? 'Direct Vision (1 call)' : '3-Slide Vision Batches + Text Synthesis'} → Agnes Vision / Groq Fallback
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleAnalyze()}
          disabled={analyzing || orderedSlides.length === 0}
          className="inline-flex items-center gap-2 self-start rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow transition hover:bg-emerald-500 disabled:cursor-wait disabled:opacity-60 sm:self-auto"
        >
          {analyzing ? (
            <>
              <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-white border-t-transparent" />
              <span>Analyzing… ({elapsedSec.toFixed(1)}s)</span>
            </>
          ) : (
            <span>{buttonLabel}</span>
          )}
        </button>
      </div>

      {/* Carousel Slide Order List (with Up/Down reorder buttons when 2+ slides) */}
      {orderedSlides.length >= 2 && (
        <div className="space-y-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Carousel Slide Order ({orderedSlides.length} slides)</span>
            <span>Slide 1 = Hook</span>
          </div>
          <ul className="space-y-1.5">
            {orderedSlides.map((slide, idx) => (
              <li
                key={slide.asset_id}
                className="flex items-center justify-between gap-2 rounded-md border border-slate-800/80 bg-slate-900/70 px-2.5 py-1.5 text-xs"
              >
                <div className="flex items-center gap-2 truncate">
                  <span className="rounded bg-indigo-500/20 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-indigo-300">
                    #{idx + 1}
                  </span>
                  <span className="truncate text-slate-200" title={slide.original_filename}>
                    {slide.original_filename}
                  </span>
                  {slide.width && slide.height && (
                    <span className="text-[11px] text-slate-500">
                      {slide.width}×{slide.height}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={idx === 0 || analyzing}
                    onClick={() => moveSlide(idx, -1)}
                    className="rounded border border-slate-700 px-1.5 py-0.5 text-[11px] text-slate-300 hover:border-indigo-500 disabled:opacity-30"
                    title="Move slide up"
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    disabled={idx === orderedSlides.length - 1 || analyzing}
                    onClick={() => moveSlide(idx, 1)}
                    className="rounded border border-slate-700 px-1.5 py-0.5 text-[11px] text-slate-300 hover:border-indigo-500 disabled:opacity-30"
                    title="Move slide down"
                  >
                    ↓
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-300">
          {error}
        </div>
      )}

      {result && tel && (
        <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/70 p-4">
          {/* Verdict + Total Latency */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-3">
            <div className="flex flex-wrap items-center gap-2">
              {result.verdict === 'good' ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-semibold text-emerald-300 ring-1 ring-emerald-500/30">
                  ✓ Verdict: good
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-0.5 text-xs font-semibold text-rose-300 ring-1 ring-rose-500/30">
                  ✕ Verdict: unreadable
                </span>
              )}
              <span className="text-xs text-slate-300">{result.verdict_reason}</span>
            </div>
            <span className="font-mono text-xs text-slate-400">Total: {totalSec}s</span>
          </div>

          {/* Telemetry Strip */}
          <div className="flex flex-wrap gap-2 text-[11px]">
            <span className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-slate-300">
              Images: <strong className="text-white">{tel.image_count}</strong>
            </span>
            <span className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-slate-300">
              Batches: <strong className="text-white">{tel.batch_count}</strong>
            </span>
            <span className="rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-slate-300">
              Compressed: <strong className="text-white">{formatBytesKb(tel.total_compressed_bytes)}</strong>
            </span>
            <span
              className={`rounded-md border px-2.5 py-1 ${
                tel.llm_provider === 'groq_fallback'
                  ? 'border-amber-500/30 bg-amber-500/10 text-amber-200'
                  : 'border-indigo-500/30 bg-indigo-500/10 text-indigo-200'
              }`}
              title={tel.fallback_reason ?? 'Primary Vision LLM succeeded'}
            >
              LLM:{' '}
              <strong>
                {tel.llm_provider} ({tel.llm_model})
              </strong>
              {tel.fallback_triggered ? ' · Failover active' : ''}
            </span>
          </div>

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
                <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
                  <h3 className="text-xs font-semibold text-indigo-300">
                    Detected Hooks ({brief.detected_hooks.length})
                  </h3>
                  <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                    {brief.detected_hooks.map((hook, idx) => (
                      <li key={idx}>{hook}</li>
                    ))}
                  </ul>
                </div>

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

              {/* Visual Highlights */}
              {brief.visual_highlights && brief.visual_highlights.length > 0 && (
                <div className="space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
                  <h3 className="text-xs font-semibold text-sky-300">
                    Visual Highlights ({brief.visual_highlights.length})
                  </h3>
                  <ul className="list-disc space-y-1 pl-4 text-xs text-slate-200">
                    {brief.visual_highlights.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Ordered Slide Alt-Texts */}
              {brief.alt_texts && brief.alt_texts.length > 0 && (
                <div className="space-y-2 rounded-lg border border-slate-800/80 bg-slate-900/40 p-3">
                  <h3 className="text-xs font-semibold text-slate-300">
                    Ordered Slide Alt-Texts ({brief.alt_texts.length})
                  </h3>
                  <ul className="space-y-1.5">
                    {brief.alt_texts.map((alt, idx) => (
                      <li
                        key={idx}
                        className="flex items-start gap-2 rounded-md border border-slate-800/60 bg-slate-950/60 px-2.5 py-1.5 text-xs text-slate-200"
                      >
                        <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-emerald-300">
                          Slide {idx + 1}
                        </span>
                        <span>{alt}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Clean SEO Keywords (no # prefix) */}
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

              {/* Expandable OCR Text Accordion */}
              {brief.ocr_text && (
                <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3">
                  <button
                    type="button"
                    onClick={() => setShowOcr((prev) => !prev)}
                    className="flex w-full items-center justify-between text-left text-xs font-medium text-slate-300 hover:text-white"
                  >
                    <span>Extracted OCR Text ({brief.ocr_text.length} chars)</span>
                    <span className="text-slate-500">
                      {showOcr ? '▴ Hide OCR text' : '▾ View OCR text'}
                    </span>
                  </button>
                  {showOcr && (
                    <pre className="mt-2 max-h-56 overflow-y-auto whitespace-pre-wrap rounded-md bg-slate-950 p-3 font-sans text-xs leading-relaxed text-slate-300">
                      {brief.ocr_text}
                    </pre>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

export default ImageIngestPanel;
