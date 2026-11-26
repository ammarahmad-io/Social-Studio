import { Menu, Play, RefreshCw, ServerOff } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { AccountsDrawer } from './components/AccountsDrawer';
import { ApprovalStudio } from './components/approval/ApprovalStudio';
import { AdvancedTools } from './components/composer/AdvancedTools';
import { DetailsCard } from './components/composer/DetailsCard';
import { Hero } from './components/composer/Hero';
import { PlatformPicker } from './components/composer/PlatformPicker';
import { PostTypePicker } from './components/composer/PostTypePicker';
import { RecentJobsCard } from './components/composer/RecentJobsCard';
import { StartBar } from './components/composer/StartBar';
import { Sidebar, type DrawerKey } from './components/layout/Sidebar';
import { PipelineRunnerPanel } from './components/PipelineRunnerPanel';
import { RecentJobsDrawer } from './components/RecentJobsDrawer';
import { SearchSettingsDrawer } from './components/SearchSettingsDrawer';
import { StorageSettingsDrawer } from './components/StorageSettingsDrawer';
import { Toasts, type ToastItem } from './components/ui/Toasts';
import { UploadZone } from './components/UploadZone';
import { usePipelineRun } from './hooks/usePipelineRun';
import { useStudioStore } from './store/useStudioStore';

function BackendOfflineBanner({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="card flex flex-col gap-3 border-amber-200 bg-amber-50/90 p-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-amber-100 text-amber-700">
          <ServerOff size={18} />
        </span>
        <div>
          <p className="text-sm font-bold text-amber-900">Can't reach the studio server</p>
          <p className="text-xs text-amber-800/80">
            Start the FastAPI backend on port 8000, then retry. Platforms and saved jobs load from there.
          </p>
        </div>
      </div>
      <button type="button" onClick={onRetry} className="btn-ghost shrink-0">
        <RefreshCw size={14} /> Retry
      </button>
    </div>
  );
}

export function App() {
  const {
    workspaceView,
    error,
    storageNotice,
    oauthNotice,
    fetchSpecs,
    fetchStorageSettings,
    fetchSearchSettings,
    fetchRecentPosts,
    fetchConnectedAccounts,
    setStorageNotice,
    setOauthNotice,
  } = useStudioStore();

  const { runPipeline } = usePipelineRun();
  const [openDrawer, setOpenDrawer] = useState<DrawerKey | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [flash, setFlash] = useState<string | null>(null);

  const loadEverything = useCallback(() => {
    void fetchSpecs();
    void fetchStorageSettings();
    void fetchSearchSettings();
    void fetchRecentPosts();
    void fetchConnectedAccounts();
  }, [fetchSpecs, fetchStorageSettings, fetchSearchSettings, fetchRecentPosts, fetchConnectedAccounts]);

  useEffect(() => {
    loadEverything();

    // Handle OAuth callback query parameters.
    const params = new URLSearchParams(window.location.search);
    const oauthProvider = params.get('oauth_provider');
    const oauthStatus = params.get('oauth_status');
    const oauthError = params.get('oauth_error');
    if (oauthProvider && oauthStatus) {
      if (oauthStatus === 'connected') {
        setOauthNotice({ type: 'success', message: `Connected your ${oauthProvider} account.` });
        void fetchConnectedAccounts();
      } else {
        setOauthNotice({ type: 'error', message: oauthError || `Couldn't connect ${oauthProvider}.` });
      }
      window.history.replaceState({}, document.title, window.location.pathname);
    }
  }, [loadEverything, fetchConnectedAccounts, setOauthNotice]);

  // Auto-dismiss transient notices.
  useEffect(() => {
    if (!storageNotice) return;
    const timer = window.setTimeout(() => setStorageNotice(null), 8000);
    return () => window.clearTimeout(timer);
  }, [storageNotice, setStorageNotice]);

  useEffect(() => {
    if (!flash) return;
    const timer = window.setTimeout(() => setFlash(null), 3500);
    return () => window.clearTimeout(timer);
  }, [flash]);

  // Escape closes whichever drawer / mobile menu is open.
  useEffect(() => {
    if (!openDrawer && !mobileNavOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpenDrawer(null);
        setMobileNavOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [openDrawer, mobileNavOpen]);

  const closeDrawer = () => setOpenDrawer(null);

  const toasts: ToastItem[] = [
    ...(oauthNotice
      ? [
          {
            id: 'oauth',
            tone: oauthNotice.type === 'success' ? ('success' as const) : ('error' as const),
            message: oauthNotice.message,
            onDismiss: () => setOauthNotice(null),
          },
        ]
      : []),
    ...(storageNotice
      ? [{ id: 'storage', tone: 'info' as const, message: storageNotice, onDismiss: () => setStorageNotice(null) }]
      : []),
    ...(flash ? [{ id: 'flash', tone: 'success' as const, message: flash, onDismiss: () => setFlash(null) }] : []),
  ];

  return (
    <div className="flex min-h-screen">
      <Sidebar
        onOpenDrawer={setOpenDrawer}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />

      <div className="min-w-0 flex-1">
        {/* Mobile header */}
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-white/60 bg-white/70 px-4 py-3 backdrop-blur-xl lg:hidden">
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-400 via-violet-500 to-fuchsia-500 text-white">
              <Play size={14} className="ml-0.5" fill="currentColor" strokeWidth={0} />
            </span>
            <span className="font-extrabold tracking-tight text-ink">Social Studio</span>
          </div>
          <button
            type="button"
            onClick={() => setMobileNavOpen(true)}
            aria-label="Open menu"
            className="rounded-xl p-2 text-ink hover:bg-indigo-50"
          >
            <Menu size={20} />
          </button>
        </header>

        <main className="mx-auto max-w-[1440px] space-y-5 px-4 py-5 sm:px-6 lg:px-8 lg:py-8">
          {error && <BackendOfflineBanner onRetry={loadEverything} />}

          {workspaceView === 'approval' ? (
            <ApprovalStudio onOpenAccounts={() => setOpenDrawer('accounts')} onNotify={setFlash} />
          ) : (
            <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-12">
              <div className="space-y-5 xl:col-span-8">
                <Hero />
                <div className="grid gap-5 md:grid-cols-12">
                  <div className="md:col-span-5">
                    <PostTypePicker />
                  </div>
                  <div className="md:col-span-7">
                    <PlatformPicker />
                  </div>
                </div>
                <UploadZone />
                <DetailsCard />
                <StartBar onStart={(force) => void runPipeline(force)} />
                <div className="xl:hidden">
                  <PipelineRunnerPanel />
                </div>
                <AdvancedTools />
              </div>

              <aside className="space-y-5 xl:sticky xl:top-8 xl:col-span-4">
                <div className="hidden xl:block">
                  <PipelineRunnerPanel />
                </div>
                <RecentJobsCard onViewAll={() => setOpenDrawer('jobs')} />
              </aside>
            </div>
          )}
        </main>
      </div>

      <StorageSettingsDrawer open={openDrawer === 'storage'} onClose={closeDrawer} />
      <SearchSettingsDrawer open={openDrawer === 'search'} onClose={closeDrawer} />
      <AccountsDrawer open={openDrawer === 'accounts'} onClose={closeDrawer} />
      <RecentJobsDrawer open={openDrawer === 'jobs'} onClose={closeDrawer} />
      <Toasts items={toasts} />
    </div>
  );
}

export default App;
