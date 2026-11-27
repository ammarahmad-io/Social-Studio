import { CloudCog, Laptop, LoaderCircle, PowerOff, Save } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { ChoiceCard } from '../components/ui/ChoiceCard';
import { PageHeader } from '../components/ui/PageHeader';
import { Skeleton } from '../components/ui/Skeleton';
import { useStudioStore } from '../store/useStudioStore';
import type { SearchProvider, TestSearchResult } from '../types/media';

export function SearchSettingsPage() {
  const { searchSettings, searchLoading, searchError, saveSearchSettings, testSearchConnection, fetchSearchSettings } =
    useStudioStore();

  const [provider, setProvider] = useState<SearchProvider>('wigolo');
  const [autoFallback, setAutoFallback] = useState(true);
  const [wigoloUrl, setWigoloUrl] = useState('http://127.0.0.1:3333');
  const [tavilyKey, setTavilyKey] = useState('');
  const [clearKeyRequested, setClearKeyRequested] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<TestSearchResult | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!searchSettings) void fetchSearchSettings();
  }, []);

  useEffect(() => {
    if (!searchSettings) return;
    setProvider(searchSettings.preferred_provider);
    setAutoFallback(searchSettings.auto_fallback);
    setWigoloUrl(searchSettings.wigolo_base_url || 'http://127.0.0.1:3333');
    setTavilyKey('');
    setClearKeyRequested(false);
    setTestResult(null);
  }, [searchSettings]);

  const handleTest = async (target: 'wigolo' | 'tavily') => {
    setTesting(true);
    setTestResult(null);
    setTestResult(
      await testSearchConnection(
        target === 'wigolo'
          ? { provider: 'wigolo', wigolo_base_url: wigoloUrl }
          : { provider: 'tavily', tavily_api_key: tavilyKey || undefined },
      ),
    );
    setTesting(false);
  };

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    setSaved(false);
    const ok = await saveSearchSettings({
      preferred_provider: provider,
      auto_fallback: autoFallback,
      wigolo_base_url: wigoloUrl,
      tavily_api_key: tavilyKey || undefined,
      clear_tavily_key: clearKeyRequested,
    });
    if (ok) {
      setSaved(true);
      setTavilyKey('');
      setClearKeyRequested(false);
    }
  };

  const hasSavedKey = Boolean(searchSettings?.has_tavily_key) && !clearKeyRequested;
  const select = (value: SearchProvider) => {
    setProvider(value);
    setTestResult(null);
  };

  const testLine =
    testResult && testResult.provider === provider ? (
      <span className={`text-sm ${testResult.ok ? 'text-emerald-700' : 'text-rose-600'}`}>
        {testResult.ok ? '✓ ' : '✕ '}
        {testResult.message}
      </span>
    ) : null;

  return (
    <form onSubmit={handleSave} className="mx-auto max-w-4xl space-y-6">
      <PageHeader
        eyebrow="Settings"
        title="Web search"
        description="The AI researches what's working on each platform before writing your copy. Pick how it searches."
        actions={
          <button type="submit" disabled={searchLoading || !searchSettings} className="btn-primary">
            {searchLoading ? <LoaderCircle size={15} className="animate-spin" /> : <Save size={15} />}
            {searchLoading ? 'Saving…' : 'Save changes'}
          </button>
        }
      />

      {searchError && <p className="rounded-2xl bg-rose-50 px-4 py-2.5 text-sm text-rose-700" role="alert">{searchError}</p>}
      {saved && !searchError && (
        <p className="rounded-2xl bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800" role="status">Search settings saved.</p>
      )}

      <section className="card space-y-4 p-5 sm:p-6">
        <h2 className="card-title">Search provider</h2>
        {!searchSettings ? (
          <div role="status" aria-label="Loading search settings" className="grid gap-3 sm:grid-cols-3">
            <Skeleton className="h-24 rounded-2xl" />
            <Skeleton className="h-24 rounded-2xl" />
            <Skeleton className="h-24 rounded-2xl" />
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-3">
            <ChoiceCard
              name="search-provider"
              checked={provider === 'wigolo'}
              onSelect={() => select('wigolo')}
              icon={<Laptop size={19} />}
              title="Wigolo"
              badge="Free"
              description="Runs locally on your computer."
            />
            <ChoiceCard
              name="search-provider"
              checked={provider === 'tavily'}
              onSelect={() => select('tavily')}
              icon={<CloudCog size={19} />}
              title="Tavily"
              description="Managed cloud search (needs an API key)."
            />
            <ChoiceCard
              name="search-provider"
              checked={provider === 'off'}
              onSelect={() => select('off')}
              icon={<PowerOff size={19} />}
              title="Off"
              description="Skip web research and use only your media."
            />
          </div>
        )}
        <label className="flex items-center gap-2.5 text-sm text-ink">
          <input type="checkbox" className="h-4 w-4 accent-indigo-500" checked={autoFallback} onChange={(e) => setAutoFallback(e.target.checked)} />
          If the chosen provider fails, try the other one automatically
        </label>
      </section>

      {searchSettings && provider === 'wigolo' && (
        <section className="card space-y-4 p-5 sm:p-6">
          <div>
            <h2 className="card-title">Wigolo address</h2>
            <p className="mt-0.5 text-xs text-muted">
              Start it in a terminal with <code className="rounded bg-indigo-50 px-1.5 py-0.5 text-indigo-700">npx wigolo serve</code>
            </p>
          </div>
          <input className="input-light max-w-md" placeholder="http://127.0.0.1:3333" value={wigoloUrl} onChange={(e) => setWigoloUrl(e.target.value)} aria-label="Wigolo URL" />
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" onClick={() => void handleTest('wigolo')} disabled={testing} className="btn-ghost">
              {testing && <LoaderCircle size={14} className="animate-spin" />}
              {testing ? 'Testing…' : 'Test Wigolo'}
            </button>
            {testLine}
          </div>
        </section>
      )}

      {searchSettings && provider === 'tavily' && (
        <section className="card space-y-4 p-5 sm:p-6">
          <div>
            <h2 className="card-title">Tavily API key</h2>
            <p className="mt-0.5 text-xs text-muted">Encrypted before saving and never sent back to the browser.</p>
          </div>
          {hasSavedKey && (
            <div className="flex max-w-md items-center justify-between rounded-2xl bg-emerald-50 px-3.5 py-2.5 text-sm text-emerald-800">
              <span>✓ Key saved ({searchSettings.tavily_key_hint ?? 'tvly-••••'})</span>
              <button type="button" onClick={() => setClearKeyRequested(true)} className="text-xs font-semibold text-rose-600 hover:underline">
                Remove
              </button>
            </div>
          )}
          {clearKeyRequested && <p className="text-xs text-amber-700">The saved key will be removed when you save.</p>}
          <input
            className="input-light max-w-md"
            type="password"
            placeholder={hasSavedKey ? 'Paste a new key (leave blank to keep the saved one)' : 'tvly-dev-…'}
            value={tavilyKey}
            onChange={(e) => {
              setTavilyKey(e.target.value);
              if (e.target.value) setClearKeyRequested(false);
            }}
            autoComplete="new-password"
            aria-label="Tavily API key"
          />
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" onClick={() => void handleTest('tavily')} disabled={testing} className="btn-ghost">
              {testing && <LoaderCircle size={14} className="animate-spin" />}
              {testing ? 'Testing…' : 'Test Tavily'}
            </button>
            {testLine}
          </div>
        </section>
      )}
    </form>
  );
}

export default SearchSettingsPage;
