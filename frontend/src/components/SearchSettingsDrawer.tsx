import { useEffect, useState, type FormEvent } from 'react';
import { useStudioStore } from '../store/useStudioStore';
import type { SearchProvider, TestSearchResult } from '../types/media';

interface Props {
  open: boolean;
  onClose: () => void;
}

const inputClass =
  'w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none disabled:opacity-50';

export function SearchSettingsDrawer({ open, onClose }: Props) {
  const { searchSettings, searchLoading, searchError, saveSearchSettings, testSearchConnection } =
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
    if (!open || !searchSettings) return;
    setProvider(searchSettings.preferred_provider);
    setAutoFallback(searchSettings.auto_fallback);
    setWigoloUrl(searchSettings.wigolo_base_url || 'http://127.0.0.1:3333');
    setTavilyKey('');
    setClearKeyRequested(false);
    setTestResult(null);
    setSaved(false);
  }, [open, searchSettings]);

  if (!open) return null;

  const handleTest = async (targetProvider: 'wigolo' | 'tavily') => {
    setTesting(true);
    setTestResult(null);
    const result = await testSearchConnection(
      targetProvider === 'wigolo'
        ? { provider: 'wigolo', wigolo_base_url: wigoloUrl }
        : { provider: 'tavily', tavily_api_key: tavilyKey || undefined },
    );
    setTestResult(result);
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

  const providerOption = (value: SearchProvider, title: string, subtitle: string) => (
    <label
      className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition ${
        provider === value
          ? 'border-indigo-500 bg-indigo-500/10'
          : 'border-slate-800 hover:border-slate-700'
      }`}
    >
      <input
        type="radio"
        name="search_provider"
        className="mt-1 accent-indigo-500"
        checked={provider === value}
        onChange={() => {
          setProvider(value);
          setTestResult(null);
        }}
      />
      <span>
        <span className="block text-sm font-medium text-white">{title}</span>
        <span className="block text-xs text-slate-400">{subtitle}</span>
      </span>
    </label>
  );

  const hasSavedKey = Boolean(searchSettings?.has_tavily_key) && !clearKeyRequested;

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <button type="button" aria-label="Close" className="absolute inset-0 bg-[#120f26]/45 backdrop-blur-sm" onClick={onClose} />
      <form
        onSubmit={handleSave}
        className="relative z-50 flex h-full w-full max-w-md flex-col gap-5 overflow-y-auto border-l border-white/10 bg-gradient-to-b from-[#1c1838] to-[#120f24] sm:rounded-l-[2rem] p-6 shadow-2xl"
      >
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-white">Web Search Settings</h2>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-white">
            ✕
          </button>
        </div>

        <div className="space-y-2">
          {providerOption('wigolo', 'Wigolo (Local · $0)', 'Fast local web search & page fetch daemon.')}
          {providerOption('tavily', 'Tavily (Cloud API)', 'Managed cloud search & URL extraction via Tavily.')}
          {providerOption('off', 'Off (Brief Only)', 'Skip live web search and rely solely on ContentBrief.')}
        </div>

        {/* Wigolo Local Controls */}
        {provider === 'wigolo' && (
          <fieldset className="space-y-3 rounded-lg border border-slate-800 bg-slate-950/40 p-3.5">
            <legend className="px-1 text-xs font-medium text-slate-300">Wigolo Local Daemon</legend>
            <input
              className={inputClass}
              placeholder="http://127.0.0.1:3333"
              value={wigoloUrl}
              onChange={(e) => setWigoloUrl(e.target.value)}
            />
            <p className="text-xs text-slate-400">
              Start locally in a terminal with:{' '}
              <code className="rounded bg-slate-900 px-1.5 py-0.5 text-indigo-300">npx wigolo serve</code>
            </p>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => void handleTest('wigolo')}
                disabled={testing}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-indigo-500 disabled:opacity-50"
              >
                {testing ? 'Testing…' : 'Test Wigolo'}
              </button>
              {testResult && testResult.provider === 'wigolo' && (
                <span className={`text-xs ${testResult.ok ? 'text-emerald-400' : 'text-rose-400'}`}>
                  {testResult.ok ? '✓ ' : '✕ '}
                  {testResult.message}
                </span>
              )}
            </div>
          </fieldset>
        )}

        {/* Tavily Cloud Controls */}
        {provider === 'tavily' && (
          <fieldset className="space-y-3 rounded-lg border border-slate-800 bg-slate-950/40 p-3.5">
            <legend className="px-1 text-xs font-medium text-slate-300">Tavily API Key</legend>

            {hasSavedKey && (
              <div className="flex items-center justify-between rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
                <span>
                  ✓ Encrypted key saved ({searchSettings?.tavily_key_hint ?? 'tvly-••••'})
                </span>
                <button
                  type="button"
                  onClick={() => setClearKeyRequested(true)}
                  className="text-rose-300 underline hover:text-rose-200"
                >
                  Clear
                </button>
              </div>
            )}

            {clearKeyRequested && (
              <p className="text-xs text-amber-300">
                Saved Tavily key will be cleared when you click Save Settings.
              </p>
            )}

            <input
              className={inputClass}
              type="password"
              placeholder={hasSavedKey ? 'Paste new Tavily key (leave blank to keep saved)' : 'tvly-dev-...'}
              value={tavilyKey}
              onChange={(e) => {
                setTavilyKey(e.target.value);
                if (e.target.value) setClearKeyRequested(false);
              }}
              autoComplete="new-password"
            />
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => void handleTest('tavily')}
                disabled={testing}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-indigo-500 disabled:opacity-50"
              >
                {testing ? 'Testing…' : 'Test Tavily'}
              </button>
              {testResult && testResult.provider === 'tavily' && (
                <span className={`text-xs ${testResult.ok ? 'text-emerald-400' : 'text-rose-400'}`}>
                  {testResult.ok ? '✓ ' : '✕ '}
                  {testResult.message}
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500">
              Your Tavily key is Fernet-encrypted in Neon before saving and is never returned to the browser.
            </p>
          </fieldset>
        )}

        <label className="flex items-center gap-2 text-sm text-slate-300">
          <input
            type="checkbox"
            className="accent-indigo-500"
            checked={autoFallback}
            onChange={(e) => setAutoFallback(e.target.checked)}
          />
          Auto-fallback if primary search fails
        </label>

        {searchError && <p className="text-sm text-rose-400">{searchError}</p>}
        {saved && !searchError && <p className="text-sm text-emerald-400">Search settings saved.</p>}

        <div className="mt-auto flex justify-end gap-2 pt-4">
          <button type="button" onClick={onClose} className="rounded-lg px-4 py-2 text-sm text-slate-300 hover:text-white">
            Close
          </button>
          <button
            type="submit"
            disabled={searchLoading}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {searchLoading ? 'Saving…' : 'Save Settings'}
          </button>
        </div>
      </form>
    </div>
  );
}

export default SearchSettingsDrawer;
