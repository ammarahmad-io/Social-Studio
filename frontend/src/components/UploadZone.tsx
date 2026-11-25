import { useRef, useState, type DragEvent } from 'react';
import { uploadFileWithFallback } from '../lib/upload';
import { useStudioStore } from '../store/useStudioStore';
import type { MediaAssetItem } from '../types/media';

const formatSize = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`;

function ProviderBadge({ provider }: { provider: MediaAssetItem['storage_provider'] }) {
  return provider === 'r2' ? (
    <span className="rounded-full bg-orange-500/10 px-2 py-0.5 text-[11px] font-medium text-orange-300 ring-1 ring-orange-500/30">
      Stored on R2
    </span>
  ) : (
    <span className="rounded-full bg-sky-500/10 px-2 py-0.5 text-[11px] font-medium text-sky-300 ring-1 ring-sky-500/30">
      Stored Locally
    </span>
  );
}

function AssetCard({
  asset,
  onDelete,
}: {
  asset: MediaAssetItem;
  onDelete: (assetId: string) => void;
}) {
  const report = asset.preflight_report;
  const placements = Object.entries(report?.placements ?? {});
  const pageCount =
    typeof report?.metadata?.page_count === 'number' ? report.metadata.page_count : null;

  return (
    <li className="space-y-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="truncate text-sm font-medium text-white" title={asset.original_filename}>
          {asset.original_filename}
        </span>
        <div className="flex items-center gap-2">
          {asset.fallback_used && (
            <span className="rounded-full bg-amber-500/10 px-2 py-0.5 text-[11px] text-amber-300 ring-1 ring-amber-500/30">
              Fallback
            </span>
          )}
          <ProviderBadge provider={asset.storage_provider} />
          <button
            type="button"
            onClick={() => onDelete(asset.asset_id)}
            title="Delete uploaded file"
            className="inline-flex items-center gap-1 rounded-md border border-slate-800 bg-slate-900 px-2 py-0.5 text-xs text-slate-400 transition hover:border-rose-500/50 hover:bg-rose-500/10 hover:text-rose-300"
          >
            <span aria-hidden>✕</span>
            <span>Delete</span>
          </button>
        </div>
      </div>
      <p className="text-xs text-slate-400">
        {asset.mime_type} · {formatSize(asset.file_size_bytes)}
        {asset.width && asset.height ? ` · ${asset.width}×${asset.height}` : ''}
        {asset.duration_sec ? ` · ${asset.duration_sec}s` : ''}
        {asset.fps ? ` · ${asset.fps}fps` : ''}
        {pageCount ? ` · ${pageCount} page(s)` : ''}
      </p>
      {report?.converted && (
        <p className="text-xs text-indigo-300">
          Auto-optimized ({report.converted.reasons?.join(', ') || `${report.converted.original_mime_type} → JPEG`}
          {report.converted.original_dimensions &&
          report.converted.new_dimensions &&
          report.converted.original_dimensions !== report.converted.new_dimensions
            ? `, ${report.converted.original_dimensions} → ${report.converted.new_dimensions}`
            : ''}
          ) for platform compatibility.
        </p>
      )}
      {report?.error ? (
        <p className="text-xs text-rose-400">Preflight failed: {report.error}</p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {placements.map(([key, result]) => (
            <span
              key={key}
              title={result.issues.join('\n') || 'All checks passed'}
              className={`rounded px-2 py-0.5 text-[11px] font-medium ring-1 ${
                result.passed
                  ? 'bg-emerald-500/10 text-emerald-300 ring-emerald-500/30'
                  : 'bg-rose-500/10 text-rose-300 ring-rose-500/30'
              }`}
            >
              {result.passed ? '✓' : '✕'} {result.label ?? key}
            </span>
          ))}
        </div>
      )}
      {placements.some(([, r]) => !r.passed) && (
        <ul className="list-disc space-y-0.5 pl-5 text-[11px] text-rose-300/90">
          {placements
            .filter(([, r]) => !r.passed)
            .flatMap(([key, r]) => r.issues.map((issue) => <li key={`${key}-${issue}`}>{r.label ?? key}: {issue}</li>))}
        </ul>
      )}
    </li>
  );
}

export function UploadZone() {
  const {
    selectedPlacements,
    uploading,
    uploadProgress,
    uploadedAssets,
    storageSettings,
    removeUploadedAsset,
    clearUploadedAssets,
  } = useStudioStore();
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleFiles = async (files: FileList | null) => {
    if (!files?.length) return;
    setError(null);
    for (const file of Array.from(files)) {
      try {
        await uploadFileWithFallback(file, selectedPlacements);
      } catch (err) {
        setError(`${file.name}: ${err instanceof Error ? err.message : 'Upload failed'}`);
      }
    }
    if (inputRef.current) inputRef.current.value = '';
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (!uploading) void handleFiles(event.dataTransfer.files);
  };

  return (
    <section className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/60 p-6">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold text-white">Media Upload &amp; Preflight</h2>
        <span className="text-xs text-slate-400">
          Target: {storageSettings?.preferred_provider === 'r2' ? 'Cloudflare R2' : 'Local Host'}
        </span>
      </div>

      <div
        role="button"
        tabIndex={0}
        onClick={() => !uploading && inputRef.current?.click()}
        onKeyDown={(e) => e.key === 'Enter' && !uploading && inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed px-4 py-10 text-center transition ${
          dragging ? 'border-indigo-500 bg-indigo-500/10' : 'border-slate-700 hover:border-slate-600'
        } ${uploading ? 'cursor-wait opacity-70' : ''}`}
      >
        <p className="text-sm text-slate-200">
          {uploading ? 'Uploading…' : 'Drag & drop videos, images, or PDFs, or click to browse'}
        </p>
        <p className="mt-1 text-xs text-slate-500">
          Auto-detects Post Type &amp; validates against {selectedPlacements.length || 'all'} selected placement(s)
        </p>
        <input
          ref={inputRef}
          type="file"
          accept="image/*,video/*,application/pdf,.pdf"
          multiple
          className="hidden"
          onChange={(e) => void handleFiles(e.target.files)}
        />
      </div>

      {uploading && (
        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
          <div className="h-full bg-indigo-500 transition-all" style={{ width: `${uploadProgress}%` }} />
        </div>
      )}

      {error && <p className="text-sm text-rose-400">{error}</p>}

      {uploadedAssets.length > 0 && (
        <div className="space-y-2.5">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Uploaded Media ({uploadedAssets.length})</span>
            {uploadedAssets.length > 1 && (
              <button
                type="button"
                onClick={() => void clearUploadedAssets()}
                className="text-rose-400 hover:text-rose-300"
              >
                Delete all
              </button>
            )}
          </div>
          <ul className="space-y-3">
            {uploadedAssets.map((asset) => (
              <AssetCard
                key={asset.asset_id}
                asset={asset}
                onDelete={(id) => void removeUploadedAsset(id)}
              />
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

export default UploadZone;
