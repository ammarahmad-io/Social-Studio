import { Menu, Play, RefreshCw, ServerOff } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { ApprovalStudio } from './components/approval/ApprovalStudio';
import { AdvancedTools } from './components/composer/AdvancedTools';
import { DetailsCard } from './components/composer/DetailsCard';
import { Hero } from './components/composer/Hero';
import { PlatformPicker } from './components/composer/PlatformPicker';
import { PostTypePicker } from './components/composer/PostTypePicker';
import { RecentJobsCard } from './components/composer/RecentJobsCard';
import { StartBar } from './components/composer/StartBar';
import { Sidebar } from './components/layout/Sidebar';
import { PipelineRunnerPanel } from './components/PipelineRunnerPanel';
import { Toasts, type ToastItem } from './components/ui/Toasts';
import { TopProgressBar } from './components/ui/TopProgressBar';
import { UploadZone } from './components/UploadZone';
import { useFreshComposerAfterFinish } from './hooks/useFreshComposerAfterFinish';
import { usePipelineRun } from './hooks/usePipelineRun';
import { pathToView, VIEW_TITLES, viewToPath } from './lib/routes';
import { AccountsPage } from './pages/AccountsPage';
import { CompetitorsPage } from './pages/CompetitorsPage';
import { JobsPage } from './pages/JobsPage';
import { PublishPage } from './pages/PublishPage';
import { SearchSettingsPage } from './pages/SearchSettingsPage';
import { StoragePage } from './pages/StoragePage';
import { useCompetitorsStore } from './store/useCompetitorsStore';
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

function ComposerPage({ onStart, onContinue }: { onStart: (force: boolean) => void; onContinue: () => void }) {
  const setWorkspaceView = useStudioStore((s) => s.setWorkspaceView);
  return (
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
        <StartBar onStart={onStart} onContinue={onContinue} />
        <div className="xl:hidden">
          <PipelineRunnerPanel />
        </div>
        <AdvancedTools />
      </div>

      <aside className="space-y-5 xl:sticky xl:top-8 xl:col-span-4">
        <div className="hidden xl:block">
          <PipelineRunnerPanel />
        </div>
        <RecentJobsCard onViewAll={() => setWorkspaceView('jobs')} />
      </aside>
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
    fetchSearchStatus,
    fetchRecentPosts,
    fetchConnectedAccounts,
    setStorageNotice,
    setOauthNotice,
    setWorkspaceView,
  } = useStudioStore();

  const { runPipeline, continueRun } = usePipelineRun();
  useFreshComposerAfterFinish();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [flash, setFlash] = useState<string | null>(null);

  const fetchCompetitors = useCompetitorsStore((s) => s.fetchCompetitors);

  const loadEverything = useCallback(() => {
    void fetchSpecs();
    void fetchStorageSettings();
    void fetchSearchSettings();
    void fetchSearchStatus();
    void fetchRecentPosts();
    void fetchConnectedAccounts();
    void fetchCompetitors();
  }, [fetchSpecs, fetchStorageSettings, fetchSearchSettings, fetchSearchStatus, fetchRecentPosts, fetchConnectedAccounts, fetchCompetitors]);

  useEffect(() => {
    loadEverything();

    // Handle OAuth callback query parameters, then land on the Accounts page.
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
      setWorkspaceView('accounts');
    }
  }, [loadEverything, fetchConnectedAccounts, setOauthNotice, setWorkspaceView]);

  // Keep the URL in sync with the current page (so refresh / share / back work).
  useEffect(() => {
    const path = viewToPath(workspaceView);
    if (window.location.pathname !== path) {
      window.history.pushState({ view: workspaceView }, '', path);
      window.scrollTo?.({ top: 0 });
    }
    document.title = `${VIEW_TITLES[workspaceView]} · Social Studio`;
  }, [workspaceView]);

  // Browser back / forward buttons.
  useEffect(() => {
    const onPop = () => setWorkspaceView(pathToView(window.location.pathname));
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, [setWorkspaceView]);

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

  useEffect(() => {
    if (!mobileNavOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setMobileNavOpen(false);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [mobileNavOpen]);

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

  let page;
  switch (workspaceView) {
    case 'approval':
      page = <ApprovalStudio onOpenAccounts={() => setWorkspaceView('accounts')} onNotify={setFlash} />;
      break;
    case 'publish':
      page = <PublishPage onOpenAccounts={() => setWorkspaceView('accounts')} />;
      break;
    case 'jobs':
      page = <JobsPage />;
      break;
    case 'accounts':
      page = <AccountsPage />;
      break;
    case 'competitors':
      page = <CompetitorsPage />;
      break;
    case 'storage':
      page = <StoragePage />;
      break;
    case 'search':
      page = <SearchSettingsPage />;
      break;
    default:
      page = <ComposerPage onStart={(force) => void runPipeline(force)} onContinue={continueRun} />;
  }

  return (
    <div className="flex min-h-screen">
      <TopProgressBar />
      <Sidebar mobileOpen={mobileNavOpen} onCloseMobile={() => setMobileNavOpen(false)} />

      <div className="min-w-0 flex-1">
        {/* Mobile header */}
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-white/60 bg-white/70 px-4 py-3 backdrop-blur-xl lg:hidden">
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-400 via-violet-500 to-fuchsia-500 text-white">
              <Play size={14} className="ml-0.5" fill="currentColor" strokeWidth={0} />
            </span>
            <span className="font-extrabold tracking-tight text-ink">{VIEW_TITLES[workspaceView]}</span>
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
          <div key={workspaceView} className="animate-fade-up">
            {page}
          </div>
        </main>
      </div>

      <Toasts items={toasts} />
    </div>
  );
}

export default App;
