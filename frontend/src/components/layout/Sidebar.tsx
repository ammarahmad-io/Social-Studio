import {
  CheckCheck,
  Globe,
  HardDrive,
  History,
  PenSquare,
  Play,
  Target,
  UserRound,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useCompetitorsStore } from '../../store/useCompetitorsStore';
import { useStudioStore, type WorkspaceView } from '../../store/useStudioStore';

interface SidebarProps {
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

function NavButton({
  icon: Icon,
  label,
  active = false,
  badge,
  dot,
  onClick,
}: {
  icon: LucideIcon;
  label: string;
  active?: boolean;
  badge?: number | string | null;
  dot?: 'amber' | 'emerald' | null;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      className={`group flex w-full items-center gap-3 rounded-2xl px-3.5 py-2.5 text-sm font-semibold transition ${
        active
          ? 'bg-gradient-to-r from-indigo-500 to-violet-500 text-white shadow-[0_10px_24px_-10px_rgba(124,92,255,0.9)]'
          : 'text-slate-300 hover:bg-white/5 hover:text-white'
      }`}
    >
      <Icon size={18} className={active ? 'text-white' : 'text-slate-400 group-hover:text-white'} />
      <span className="flex-1 text-left">{label}</span>
      {dot && (
        <span
          className={`h-2 w-2 rounded-full ${dot === 'amber' ? 'bg-amber-400' : 'bg-emerald-400'}`}
          aria-label={dot === 'amber' ? 'Needs review' : 'Approved'}
        />
      )}
      {badge !== undefined && badge !== null && badge !== 0 && (
        <span
          className={`min-w-6 rounded-full px-1.5 py-0.5 text-center text-[11px] font-bold ${
            active ? 'bg-white/25 text-white' : 'bg-white/10 text-slate-200'
          }`}
        >
          {badge}
        </span>
      )}
    </button>
  );
}

function StatusRow({ label, value, ok, note }: { label: string; value: string; ok: boolean | null; note?: string }) {
  return (
    <div className="flex items-center justify-between gap-2 text-[11px]" title={note}>
      <span className="text-slate-400">{label}</span>
      <span className="inline-flex items-center gap-1.5 font-semibold text-slate-200">
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            ok === null ? 'bg-slate-500' : ok ? 'bg-emerald-400' : 'bg-rose-400'
          }`}
        />
        {value}
      </span>
    </div>
  );
}

export function Sidebar({ mobileOpen, onCloseMobile }: SidebarProps) {
  const {
    workspaceView,
    setWorkspaceView,
    pipelineStatus,
    recentPosts,
    connectedAccounts,
    storageSettings,
    searchSettings,
    searchStatus,
    error,
    loadingSpecs,
  } = useStudioStore();

  const competitorCount = useCompetitorsStore((s) => s.competitors.length);

  const go = (view: WorkspaceView) => {
    setWorkspaceView(view);
    onCloseMobile();
  };

  const awaitingCount = recentPosts.filter((p) => p.status === 'awaiting_approval').length;
  const hasYouTube = connectedAccounts.some((a) => a.platform === 'youtube' && a.is_active);
  // The search that will really run: Wigolo while it's up, Tavily when it takes over.
  const searchProvider = searchStatus?.active ?? searchSettings?.preferred_provider;
  const searchLabel = searchProvider
    ? { wigolo: 'Wigolo', tavily: 'Tavily', off: 'Off', none: 'Unavailable' }[searchProvider]
    : '…';
  const searchNote =
    searchStatus && searchStatus.preferred_provider === 'wigolo' && !searchStatus.wigolo_online
      ? searchStatus.active === 'tavily'
        ? "Wigolo isn't running, so Tavily is used instead"
        : "Wigolo isn't running and there's no Tavily key to use instead"
      : undefined;

  return (
    <>
      {mobileOpen && (
        <button
          type="button"
          aria-label="Close menu"
          onClick={onCloseMobile}
          className="fixed inset-0 z-40 bg-slate-950/50 backdrop-blur-sm lg:hidden"
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col bg-gradient-to-b from-[#1c1838] via-[#16132b] to-[#110e22] px-4 py-6 text-white shadow-2xl transition-transform lg:sticky lg:top-0 lg:h-screen lg:translate-x-0 lg:shadow-none ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
        aria-label="Main navigation"
      >
        <div className="mb-8 flex items-center justify-between px-2">
          <div className="flex items-center gap-2.5">
            <span className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-br from-indigo-400 via-violet-500 to-fuchsia-500 shadow-[0_8px_20px_-6px_rgba(124,92,255,0.8)]">
              <Play size={18} className="ml-0.5" fill="currentColor" strokeWidth={0} />
            </span>
            <span className="text-lg font-extrabold leading-[1.05] tracking-tight">
              Social
              <br />
              Studio
            </span>
          </div>
          <button
            type="button"
            onClick={onCloseMobile}
            className="rounded-xl p-2 text-slate-400 hover:bg-white/10 hover:text-white lg:hidden"
            aria-label="Close menu"
          >
            <X size={18} />
          </button>
        </div>

        <nav className="space-y-1">
          <NavButton
            icon={PenSquare}
            label="Composer"
            active={workspaceView === 'composer'}
            onClick={() => go('composer')}
          />
          <NavButton
            icon={CheckCheck}
            label="Approval"
            active={workspaceView === 'approval' || workspaceView === 'publish'}
            dot={
              pipelineStatus === 'awaiting_approval'
                ? 'amber'
                : pipelineStatus === 'approved'
                  ? 'emerald'
                  : null
            }
            onClick={() => go('approval')}
          />
          <NavButton
            icon={History}
            label="Recent Jobs"
            active={workspaceView === 'jobs'}
            badge={awaitingCount > 0 ? awaitingCount : recentPosts.length}
            onClick={() => go('jobs')}
          />
        </nav>

        <p className="mb-2 mt-7 px-3.5 text-[10px] font-bold uppercase tracking-[0.14em] text-slate-500">
          Settings
        </p>
        <nav className="space-y-1">
          <NavButton
            icon={UserRound}
            label="Accounts"
            active={workspaceView === 'accounts'}
            badge={connectedAccounts.length}
            onClick={() => go('accounts')}
          />
          <NavButton
            icon={Target}
            label="Competitors"
            active={workspaceView === 'competitors'}
            badge={competitorCount}
            onClick={() => go('competitors')}
          />
          <NavButton icon={HardDrive} label="Storage" active={workspaceView === 'storage'} onClick={() => go('storage')} />
          <NavButton icon={Globe} label="Web Search" active={workspaceView === 'search'} onClick={() => go('search')} />
        </nav>

        <div className="mt-auto rounded-3xl border border-white/10 bg-white/[0.04] p-4">
          <p className="mb-3 text-xs font-bold text-white">Workspace status</p>
          <div className="space-y-2">
            <StatusRow
              label="Studio server"
              value={loadingSpecs ? 'Checking' : error ? 'Offline' : 'Online'}
              ok={loadingSpecs ? null : !error}
            />
            <StatusRow
              label="Storage"
              value={storageSettings ? (storageSettings.preferred_provider === 'r2' ? 'Cloudflare R2' : 'Local') : '…'}
              ok={storageSettings ? true : null}
            />
            <StatusRow
              label="Web search"
              value={searchLabel}
              note={searchNote}
              ok={searchProvider ? searchProvider !== 'off' && searchProvider !== 'none' : null}
            />
            <StatusRow label="YouTube" value={hasYouTube ? 'Connected' : 'Not linked'} ok={hasYouTube} />
          </div>
        </div>
      </aside>
    </>
  );
}

export default Sidebar;
