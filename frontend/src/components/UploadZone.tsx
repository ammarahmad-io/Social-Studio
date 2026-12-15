import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  CloudUpload,
  Film,
  ImageIcon,
  Trash2,
  Wand2,
} from 'lucide-react';
import { useRef, useState, type DragEvent } from 'react';
import { API_BASE, withAuthQuery } from '../lib/api';
import { uploadFileWithFallback } from '../lib/upload';
import { useStudioStore } from '../store/useStudioStore';
import type { MediaAssetItem } from '../types/media';

export const formatSize = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`;

function formatDuration(sec: number): string {
  const s = Math.round(sec);
  const m = Math.floor(s / 60);
  return m > 0 ? `${m}:${String(s % 60).padStart(2, '0')}` : `${s}s`;
}

function AssetThumb({ asset }: { asset: MediaAssetItem }) {
  const [failed, setFailed] = useState(false);
  const src = withAuthQuery(`${API_BASE}/api/uploads/media/${asset.asset_id}`);
  const isVideo = asset.mime_type.startsWith('video/');
  const isImage = asset.mime_type.startsWith('image/');

  return (
    <div className="relative h-16 w-24 shrink-0 overflow-hidden rounded-xl bg-gradient-to-br from-indigo-100 to-fuchsia-100">
      {!failed && isImage && (
        <img src={src} alt="" className="h-full w-full object-cover" onError={() => setFailed(true)} />
      )}
      {!failed && isVideo && (
        <video
          src={`${src}#t=0.5`}
          muted
          preload="metadata"
          className="h-full w-full object-cover"
          onError={() => setFailed(true)}
        />
      )}
      {(failed || (!isImage && !isVideo)) && (
        <div className="flex h-full w-full items-center justify-center text-indigo-400">
          {isVideo ? <Film size={22} /> : <ImageIcon size={22} />}
        </div>
      )}
      {isVideo && asset.duration_sec ? (
        <span className="absolute bottom-1 right-1 rounded-md bg-black/70 px-1.5 py-0.5 font-mono text-[10px] text-white">
          {formatDuration(asset.duration_sec)}
        </span>
      ) : null}
    </div>
  );
}

function AssetRow({ asset, onDelete }: { asset: MediaAssetItem; onDelete: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const report = asset.preflight_report;
  const placements = Object.entries(report?.placements ?? {});
  const failing = placements.filter(([, r]) => !r.passed);
  const meta = [
    formatSize(asset.file_size_bytes),
    asset.width && asset.height ? `${asset.width}×${asset.height}` : null,
    asset.fps ? `${asset.fps}fps` : null,
  ]
    .filter(Boolean)
    .join(' · ');

  const hasIssues = Boolean(report?.error) || failing.length > 0;

  return (
    <li className="animate-fade-up rounded-2xl border border-indigo-100 bg-white/90 p-3">
      <div className="flex items-center gap-3">
        <AssetThumb asset={asset} />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-ink" title={asset.original_filename}>
            {asset.original_filename}
          </p>
          <p className="mt-0.5 text-xs text-muted">{meta}</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            {report?.error ? (
              <span className="chip bg-rose-50 text-rose-600">
                <AlertTriangle size={12} /> Check failed
              </span>
            ) : failing.length > 0 ? (
              <button
                type="button"
                onClick={() => setOpen((v) => !v)}
                className="chip bg-amber-50 text-amber-700 hover:bg-amber-100"
              >
                <AlertTriangle size={12} />
                {failing.length} platform warning{failing.length > 1 ? 's' : ''}
                <ChevronDown size={12} className={open ? 'rotate-180' : ''} />
              </button>
            ) : (
              <span className="chip bg-emerald-50 text-emerald-700">
                <CheckCircle2 size={12} /> Pre-flight passed
              </span>
            )}
            {report?.converted && (
              <span className="chip bg-indigo-50 text-indigo-600" title={report.converted.reasons?.join(', ')}>
                <Wand2 size={12} /> Auto-optimized
              </span>
            )}
            <span className="chip bg-slate-100 text-slate-500">
              {asset.storage_provider === 'r2' ? 'Cloudflare R2' : 'Local'}
              {asset.fallback_used ? ' (fallback)' : ''}
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={() => onDelete(asset.asset_id)}
          title="Remove file"
          aria-label={`Remove ${asset.original_filename}`}
          className="rounded-xl p-2 text-slate-400 transition hover:bg-rose-50 hover:text-rose-500"
        >
          <Trash2 size={16} />
        </button>
      </div>

      {hasIssues && (open || report?.error) && (
        <ul className="mt-2.5 space-y-1 rounded-xl bg-amber-50/70 p-2.5 text-[11px] text-amber-800">
          {report?.error && <li className="text-rose-600">{report.error}</li>}
          {failing.flatMap(([key, r]) =>
            r.issues.map((issue) => (
              <li key={`${key}-${issue}`}>
                <span className="font-semibold">{r.label ?? key}:</span> {issue}
              </li>
            )),
          )}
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
  const [currentFile, setCurrentFile] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleFiles = async (files: FileList | null) => {
    if (!files?.length) return;
    setError(null);
    for (const file of Array.from(files)) {
      setCurrentFile(file.name);
      try {
        await uploadFileWithFallback(file, selectedPlacements);
      } catch (err) {
        setError(`${file.name}: ${err instanceof Error ? err.message : 'Upload failed'}`);
      }
    }
    setCurrentFile(null);
    if (inputRef.current) inputRef.current.value = '';
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (!uploading) void handleFiles(event.dataTransfer.files);
  };

  const openPicker = () => !uploading && inputRef.current?.click();
  const hasAssets = uploadedAssets.length > 0;

  return (
    <section className="card p-5 sm:p-6" aria-labelledby="upload-title">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 id="upload-title" className="card-title flex items-center gap-2.5">
          <span className="step-num">3</span> Upload your media
        </h2>
        <span className="text-xs text-muted">
          Saving to{' '}
          <span className="font-semibold text-ink">
            {storageSettings?.preferred_provider === 'r2' ? 'Cloudflare R2' : 'Local storage'}
          </span>
        </span>
      </div>

      <div className={`grid gap-4 ${hasAssets ? 'lg:grid-cols-2' : ''}`}>
        <div
          role="button"
          tabIndex={0}
          aria-label="Upload media: drag and drop or browse"
          onClick={openPicker}
          onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && openPicker()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-4 py-8 text-center transition ${
            dragging
              ? 'border-indigo-500 bg-indigo-50'
              : 'border-indigo-200 bg-indigo-50/30 hover:border-indigo-400 hover:bg-indigo-50/60'
          } ${uploading ? 'cursor-wait' : 'cursor-pointer'}`}
        >
          <span className="mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-500 to-fuchsia-500 text-white shadow-[var(--shadow-glow)]">
            <CloudUpload size={26} />
          </span>
          <p className="text-sm font-semibold text-ink">
            {uploading ? 'Uploading…' : 'Drag & drop your video or images here'}
          </p>
          <p className="mt-1 text-xs text-muted">
            or <span className="font-semibold text-indigo-600 underline underline-offset-2">browse files</span>
            {' · '}MP4, MOV, JPG, PNG, WebP
          </p>
          <p className="mt-2 text-[11px] text-muted/80">
            We check each file against your selected platforms automatically.
          </p>
          <input
            ref={inputRef}
            type="file"
            accept="video/*,image/*"
            multiple
            className="hidden"
            onChange={(e) => void handleFiles(e.target.files)}
          />
        </div>

        {hasAssets && (
          <div className="space-y-2.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-ink">
                Your files <span className="text-muted">({uploadedAssets.length})</span>
              </span>
              {uploadedAssets.length > 1 && (
                <button
                  type="button"
                  onClick={() => void clearUploadedAssets()}
                  className="font-semibold text-rose-500 hover:text-rose-600"
                >
                  Remove all
                </button>
              )}
            </div>
            <ul className="max-h-80 space-y-2.5 overflow-y-auto pr-1">
              {uploadedAssets.map((asset) => (
                <AssetRow key={asset.asset_id} asset={asset} onDelete={(id) => void removeUploadedAsset(id)} />
              ))}
            </ul>
          </div>
        )}
      </div>

      {uploading && (
        <div className="mt-4 rounded-2xl bg-indigo-50/70 p-3">
          <div className="mb-1.5 flex items-center justify-between text-xs">
            <span className="truncate font-medium text-ink">{currentFile ?? 'Uploading'}</span>
            <span className="font-mono font-semibold text-indigo-600">{Math.round(uploadProgress)}%</span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-indigo-100">
            <div
              className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-fuchsia-500 transition-all"
              style={{ width: `${uploadProgress}%` }}
            />
          </div>
        </div>
      )}

      {error && (
        <p className="mt-3 rounded-xl bg-rose-50 px-3 py-2 text-xs text-rose-600" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

export default UploadZone;
