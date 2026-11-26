import { Cloud, HardDrive, LoaderCircle, Save, Trash2 } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { ChoiceCard } from '../components/ui/ChoiceCard';
import { PageHeader } from '../components/ui/PageHeader';
import { Skeleton } from '../components/ui/Skeleton';
import { apiFetch } from '../lib/api';
import { useStudioStore } from '../store/useStudioStore';
import type { StorageProvider, TestR2Result } from '../types/media';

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

export function StoragePage() {
  const { storageSettings, storageLoading, storageError, saveStorageSettings, testR2Connection, setRestoredMediaAssets, fetchStorageSettings } =
    useStudioStore();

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
      setLocalStats(await apiFetch<LocalUploadStats>('/api/uploads/local-stats'));
    } catch {
      /* ignore */
    }
  };

  useEffect(() => {
    void loadLocalStats();
    if (!storageSettings) void fetchStorageSettings();
  }, []);

  // Seed the form from the server copy.
  useEffect(() => {
    if (!storageSettings) return;
    setProvider(storageSettings.preferred_provider);
    setAutoFallback(storageSettings.auto_fallback_to_local);
    setAccountId(storageSettings.r2_account_id ?? '');
    setBucket(storageSettings.r2_bucket_name ?? '');
    setPublicUrl(storageSettings.r2_public_base_url ?? '');
    setAccessKey('');
    setSecretKey('');
    setTestResult(null);
  }, [storageSettings]);

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    setTestResult(
      await testR2Connection({ r2_account_id: accountId, r2_bucket_name: bucket, r2_access_key: accessKey, r2_secret_key: secretKey }),
    );
    setTesting(false);
  };

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    setSaved(false);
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

  const handleClearLocal = async () => {
    setClearingLocal(true);
    setCleanupMsg(null);
    try {
      const res = await apiFetch<{ deleted_files: number; freed_bytes: number }>('/api/uploads/local-cleanup', { method: 'DELETE' });
      setCleanupMsg(`Deleted ${res.deleted_files} file(s), ${formatBytes(res.freed_bytes)} freed.`);
      setRestoredMediaAssets([]);
      await loadLocalStats();
    } catch (err) {
      setCleanupMsg(err instanceof Error ? err.message : 'Failed to clear local uploads.');
    } finally {
      setClearingLocal(false);
    }
  };

  const hasSavedKeys = Boolean(storageSettings?.has_r2_credentials);

  return (
    <form onSubmit={handleSave} className="mx-auto max-w-4xl space-y-6">
      <PageHeader
        eyebrow="Settings"
        title="Storage"
        description="Choose where your uploaded videos and images are kept."
        actions={
          <button type="submit" disabled={storageLoading || !storageSettings} className="btn-primary">
            {storageLoading ? <LoaderCircle size={15} className="animate-spin" /> : <Save size={15} />}
            {storageLoading ? 'Saving…' : 'Save changes'}
          </button>
        }
      />

      {storageError && <p className="rounded-2xl bg-rose-50 px-4 py-2.5 text-sm text-rose-700" role="alert">{storageError}</p>}
      {saved && !storageError && (
        <p className="rounded-2xl bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800" role="status">Storage settings saved.</p>
      )}

      <section className="card space-y-4 p-5 sm:p-6">
        <h2 className="card-title">Storage location</h2>
        {!storageSettings ? (
          <div role="status" aria-label="Loading storage settings" className="grid gap-3 sm:grid-cols-2">
            <Skeleton className="h-20 rounded-2xl" />
            <Skeleton className="h-20 rounded-2xl" />
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            <ChoiceCard
              name="storage-provider"
              checked={provider === 'local'}
              onSelect={() => setProvider('local')}
              icon={<HardDrive size={19} />}
              title="This computer"
              description="Files stay on the backend server's disk (tmp_uploads)."
            />
            <ChoiceCard
              name="storage-provider"
              checked={provider === 'r2'}
              onSelect={() => setProvider('r2')}
              icon={<Cloud size={19} />}
              title="Cloudflare R2"
              badge="10 GB free"
              description="Uploads go straight from your browser to your R2 bucket."
            />
          </div>
        )}

        <label className="flex items-center gap-2.5 text-sm text-ink">
          <input type="checkbox" className="h-4 w-4 accent-indigo-500" checked={autoFallback} onChange={(e) => setAutoFallback(e.target.checked)} />
          If Cloudflare R2 fails, save to this computer instead
        </label>
      </section>

      {provider === 'r2' && storageSettings && (
        <section className="card space-y-4 p-5 sm:p-6" aria-labelledby="r2-title">
          <div>
            <h2 id="r2-title" className="card-title">Cloudflare R2 credentials</h2>
            <p className="mt-0.5 text-xs text-muted">
              Keys are encrypted before saving and never sent back to the browser. Your bucket's CORS policy must allow PUT from this site.
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-xs font-semibold text-ink">
              Account ID
              <input className="input-light" value={accountId} onChange={(e) => setAccountId(e.target.value)} />
            </label>
            <label className="space-y-1 text-xs font-semibold text-ink">
              Bucket name
              <input className="input-light" value={bucket} onChange={(e) => setBucket(e.target.value)} />
            </label>
            <label className="space-y-1 text-xs font-semibold text-ink">
              Access key ID
              <input
                className="input-light"
                placeholder={hasSavedKeys ? 'Saved (leave blank to keep)' : ''}
                value={accessKey}
                onChange={(e) => setAccessKey(e.target.value)}
                autoComplete="off"
              />
            </label>
            <label className="space-y-1 text-xs font-semibold text-ink">
              Secret access key
              <input
                className="input-light"
                type="password"
                placeholder={hasSavedKeys ? 'Saved (leave blank to keep)' : ''}
                value={secretKey}
                onChange={(e) => setSecretKey(e.target.value)}
                autoComplete="new-password"
              />
            </label>
            <label className="space-y-1 text-xs font-semibold text-ink sm:col-span-2">
              Public base URL <span className="font-normal text-muted">(optional)</span>
              <input className="input-light" value={publicUrl} onChange={(e) => setPublicUrl(e.target.value)} />
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" onClick={() => void handleTest()} disabled={testing} className="btn-ghost">
              {testing && <LoaderCircle size={14} className="animate-spin" />}
              {testing ? 'Testing…' : 'Test connection'}
            </button>
            {testResult && (
              <span className={`text-sm ${testResult.ok ? 'text-emerald-700' : 'text-rose-600'}`}>
                {testResult.ok ? '✓ ' : '✕ '}
                {testResult.message}
              </span>
            )}
          </div>
        </section>
      )}

      <section className="card flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between sm:p-6">
        <div>
          <h2 className="card-title">Local upload folder</h2>
          <p className="mt-0.5 text-xs text-muted">
            {localStats
              ? `${localStats.file_count} file(s) · ${formatBytes(localStats.total_bytes)} on disk.`
              : 'Checking disk usage…'}{' '}
            Clearing frees space but keeps every saved job and its SEO copy.
          </p>
          {cleanupMsg && <p className="mt-1.5 text-xs font-medium text-emerald-700">{cleanupMsg}</p>}
        </div>
        <button
          type="button"
          onClick={() => void handleClearLocal()}
          disabled={clearingLocal || (localStats?.file_count ?? 0) === 0}
          className="btn-ghost shrink-0 text-rose-600 hover:!border-rose-300"
        >
          {clearingLocal ? <LoaderCircle size={14} className="animate-spin" /> : <Trash2 size={14} />}
          {clearingLocal ? 'Clearing…' : 'Clear local uploads'}
        </button>
      </section>
    </form>
  );
}

export default StoragePage;
