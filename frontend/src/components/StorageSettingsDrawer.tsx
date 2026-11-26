import { useEffect, useState, type FormEvent } from 'react';
import { apiFetch } from '../lib/api';
import { useStudioStore } from '../store/useStudioStore';
import type { StorageProvider, TestR2Result } from '../types/media';

interface Props {
  open: boolean;
  onClose: () => void;
}

interface LocalUploadStats {
  file_count: number;
  total_bytes: number;
}

function formatBytes(bytes: number): string {
  if (bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

const inputClass =
  'w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none disabled:opacity-50';

export function StorageSettingsDrawer({ open, onClose }: Props) {
  const {
    storageSettings,
    storageLoading,
    storageError,
    saveStorageSettings,
    testR2Connection,
    setRestoredMediaAssets,
  } = useStudioStore();

  const [provider, setProvider] = useState<StorageProvider>('local');
  const [autoFallback, setAutoFallback] = useState(true);
  const [accountId, setAccountId] = useState('');
  const [bucket, setBucket] = useState('');
  const [publicUrl, setPublicUrl] = useState('');
  const [accessKey, setAccessKey] = useState('');
  const [secretKey, setSecretKey] = useState('');
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<TestR2Result | null>(null);
  const [saved, setSaved] = useState(false);
  const [localStats, setLocalStats] = useState<LocalUploadStats | null>(null);
  const [clearingLocal, setClearingLocal] = useState(false);
  const [cleanupMsg, setCleanupMsg] = useState<string | null>(null);

  const loadLocalStats = async () => {
    try {
      const stats = await apiFetch<LocalUploadStats>('/api/uploads/local-stats');
      setLocalStats(stats);
    } catch {
      /* ignore */
    }
  };

  // Re-seed the form from the server whenever the drawer opens
  useEffect(() => {
    if (!open) return;
    setCleanupMsg(null);
    void loadLocalStats();
    if (!storageSettings) return;
    setProvider(storageSettings.preferred_provider);
    setAutoFallback(storageSettings.auto_fallback_to_local);
    setAccountId(storageSettings.r2_account_id ?? '');
    setBucket(storageSettings.r2_bucket_name ?? '');
    setPublicUrl(storageSettings.r2_public_base_url ?? '');
    setAccessKey('');
    setSecretKey('');
    setTestResult(null);
    setSaved(false);
  }, [open, storageSettings]);

  const handleClearLocalUploads = async () => {
    setClearingLocal(true);
    setCleanupMsg(null);
    try {
      const res = await apiFetch<{ ok: boolean; deleted_files: number; freed_bytes: number }>(
        '/api/uploads/local-cleanup',
        { method: 'DELETE' },
      );
      setCleanupMsg(
        `Deleted ${res.deleted_files} file(s) from tmp_uploads/ (${formatBytes(res.freed_bytes)} freed).`,
      );
      setRestoredMediaAssets([]);
      await loadLocalStats();
    } catch (err) {
      setCleanupMsg(err instanceof Error ? err.message : 'Failed to clear tmp_uploads/.');
    } finally {
      setClearingLocal(false);
    }
  };

  if (!open) return null;

  const r2Disabled = provider !== 'r2';

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    const result = await testR2Connection({
      r2_account_id: accountId,
      r2_bucket_name: bucket,
      r2_access_key: accessKey,
      r2_secret_key: secretKey,
    });
    setTestResult(result);
    setTesting(false);
  };

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    const ok = await saveStorageSettings({
      preferred_provider: provider,
      auto_fallback_to_local: autoFallback,
      r2_account_id: accountId,
      r2_bucket_name: bucket,
      r2_public_base_url: publicUrl,
      r2_access_key: accessKey || undefined,
      r2_secret_key: secretKey || undefined,
    });
    if (ok) {
      setSaved(true);
      setAccessKey('');
      setSecretKey('');
    }
  };

  const providerOption = (value: StorageProvider, title: string, subtitle: string) => (
    <label
      className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition ${
        provider === value ? 'border-indigo-500 bg-indigo-500/10' : 'border-slate-800 hover:border-slate-700'
      }`}
    >
      <input
        type="radio"
        name="provider"
        className="mt-1 accent-indigo-500"
        checked={provider === value}
        onChange={() => setProvider(value)}
      />
      <span>
        <span className="block text-sm font-medium text-white">{title}</span>
        <span className="block text-xs text-slate-400">{subtitle}</span>
      </span>
    </label>
  );

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <button type="button" aria-label="Close" className="absolute inset-0 bg-[#120f26]/45 backdrop-blur-sm" onClick={onClose} />
      <form
        onSubmit={handleSave}
        className="relative z-50 flex h-full w-full max-w-md flex-col gap-5 overflow-y-auto border-l border-white/10 bg-gradient-to-b from-[#1c1838] to-[#120f24] sm:rounded-l-[2rem] p-6 shadow-2xl"
      >
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-white">Storage Settings</h2>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-white">
            ✕
          </button>
        </div>

        <div className="space-y-2">
          {providerOption('local', 'Local Host', 'Files are saved on the backend server disk (tmp_uploads).')}
          {providerOption('r2', 'Cloudflare R2 (Free 10 GB)', 'Direct browser uploads to your R2 bucket.')}
        </div>

        <fieldset className="space-y-3" disabled={r2Disabled}>
          <legend className="mb-1 text-sm font-medium text-slate-300">Cloudflare R2 credentials</legend>
          <input className={inputClass} placeholder="Account ID" value={accountId} onChange={(e) => setAccountId(e.target.value)} />
          <input className={inputClass} placeholder="Bucket name" value={bucket} onChange={(e) => setBucket(e.target.value)} />
          <input
            className={inputClass}
            placeholder={storageSettings?.has_r2_credentials ? 'Access Key ID (saved — leave blank to keep)' : 'Access Key ID'}
            value={accessKey}
            onChange={(e) => setAccessKey(e.target.value)}
            autoComplete="off"
          />
          <input
            className={inputClass}
            type="password"
            placeholder={storageSettings?.has_r2_credentials ? 'Secret Access Key (saved — leave blank to keep)' : 'Secret Access Key'}
            value={secretKey}
            onChange={(e) => setSecretKey(e.target.value)}
            autoComplete="new-password"
          />
          <input
            className={inputClass}
            placeholder="Public base URL (optional)"
            value={publicUrl}
            onChange={(e) => setPublicUrl(e.target.value)}
          />
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={handleTest}
              disabled={testing || r2Disabled}
              className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-200 hover:border-indigo-500 disabled:opacity-50"
            >
              {testing ? 'Testing…' : 'Test Connection'}
            </button>
            {testResult && (
              <span className={`text-xs ${testResult.ok ? 'text-emerald-400' : 'text-rose-400'}`}>
                {testResult.ok ? '✓ ' : '✕ '}
                {testResult.message}
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500">
            Keys are encrypted before being stored and are never sent back to the browser. Your R2 bucket CORS
            policy must allow PUT from this site.
          </p>
        </fieldset>

        <label className="flex items-center gap-2 text-sm text-slate-300">
          <input
            type="checkbox"
            className="accent-indigo-500"
            checked={autoFallback}
            onChange={(e) => setAutoFallback(e.target.checked)}
          />
          Auto-fallback to Local Host if R2 fails
        </label>

        {/* Local Disk Cleanup Card (backend/tmp_uploads/) */}
        <div className="space-y-2.5 rounded-xl border border-slate-800 bg-slate-950/70 p-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-xs font-semibold text-white">Local Disk Cache (`tmp_uploads/`)</h3>
              <p className="text-[11px] text-slate-400">
                {localStats
                  ? `${localStats.file_count} file(s) · ${formatBytes(localStats.total_bytes)} on disk`
                  : 'Checking local disk usage…'}
              </p>
            </div>
            <button
              type="button"
              onClick={() => void handleClearLocalUploads()}
              disabled={clearingLocal || (localStats?.file_count ?? 0) === 0}
              className="rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/25 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {clearingLocal ? 'Clearing…' : 'Clear tmp_uploads'}
            </button>
          </div>
          <p className="text-[11px] text-slate-500">
            Deletes binary video/image files from backend disk to free space while keeping your saved Neon posts and SEO copy intact.
          </p>
          {cleanupMsg && (
            <p className="text-xs text-emerald-300">{cleanupMsg}</p>
          )}
        </div>

        {storageError && <p className="text-sm text-rose-400">{storageError}</p>}
        {saved && !storageError && <p className="text-sm text-emerald-400">Settings saved.</p>}

        <div className="mt-auto flex justify-end gap-2 pt-4">
          <button type="button" onClick={onClose} className="rounded-lg px-4 py-2 text-sm text-slate-300 hover:text-white">
            Close
          </button>
          <button
            type="submit"
            disabled={storageLoading}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {storageLoading ? 'Saving…' : 'Save Settings'}
          </button>
        </div>
      </form>
    </div>
  );
}

export default StorageSettingsDrawer;
