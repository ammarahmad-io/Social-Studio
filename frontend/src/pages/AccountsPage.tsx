import { LoaderCircle, Plus, RefreshCw, ShieldCheck } from 'lucide-react';
import { useEffect, useState } from 'react';
import { PageHeader } from '../components/ui/PageHeader';
import { PlatformIcon } from '../components/ui/PlatformIcon';
import { Skeleton } from '../components/ui/Skeleton';
import type { PlatformId } from '../lib/platformMeta';
import { useStudioStore } from '../store/useStudioStore';

const UPCOMING: { platform: PlatformId; name: string; desc: string }[] = [
  { platform: 'linkedin', name: 'LinkedIn', desc: 'Personal profile posts & multi-image carousels' },
  { platform: 'instagram', name: 'Instagram', desc: 'Business / creator Reels & feed via Meta API' },
  { platform: 'facebook', name: 'Facebook', desc: 'Page posts & Reels via Meta API' },
  { platform: 'tiktok', name: 'TikTok', desc: 'Creator inbox drafts & direct video posts' },
];

function AccountAvatar({ url, name }: { url: string | null; name: string }) {
  const [failed, setFailed] = useState(false);
  if (url && !failed) {
    return (
      <img
        src={url}
        alt=""
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
        className="h-11 w-11 shrink-0 rounded-full object-cover ring-2 ring-white"
      />
    );
  }
  return (
    <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-rose-500 text-sm font-bold text-white">
      {(name || 'YT').slice(0, 2).toUpperCase()}
    </span>
  );
}

export function AccountsPage() {
  const {
    connectedAccounts,
    youtubeOAuthConfigured,
    accountsLoading,
    accountsError,
    fetchConnectedAccounts,
    startYouTubeOAuth,
    disconnectAccount,
  } = useStudioStore();
  const [disconnectingId, setDisconnectingId] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);

  useEffect(() => {
    void fetchConnectedAccounts();
  }, [fetchConnectedAccounts]);

  const youtubeAccounts = connectedAccounts.filter((a) => a.platform === 'youtube');
  const firstLoad = accountsLoading && connectedAccounts.length === 0;

  const handleConnect = async () => {
    setConnecting(true);
    await startYouTubeOAuth(); // navigates away on success
    setConnecting(false);
  };

  const handleDisconnect = async (id: string) => {
    setDisconnectingId(id);
    await disconnectAccount(id);
    setDisconnectingId(null);
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <PageHeader
        eyebrow="Settings"
        title="Connected accounts"
        description="Link the channels you publish to. Login tokens are encrypted and refreshed automatically."
        actions={
          <button type="button" onClick={() => void fetchConnectedAccounts()} disabled={accountsLoading} className="btn-ghost">
            <RefreshCw size={15} className={accountsLoading ? 'animate-spin' : ''} />
            {accountsLoading ? 'Refreshing…' : 'Refresh'}
          </button>
        }
      />

      {accountsError && (
        <p className="rounded-2xl bg-rose-50 px-4 py-2.5 text-sm text-rose-700" role="alert">
          {accountsError}
        </p>
      )}

      <section className="card p-5 sm:p-6" aria-labelledby="yt-title">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <PlatformIcon platform="youtube" size="lg" />
            <div>
              <h2 id="yt-title" className="card-title text-base">
                YouTube
              </h2>
              <p className="text-xs text-muted">Long-form videos & Shorts</p>
            </div>
          </div>
          <span className="chip bg-emerald-50 text-emerald-700">
            <ShieldCheck size={12} /> Publishing available
          </span>
        </div>

        {firstLoad ? (
          <div role="status" aria-label="Loading accounts" className="flex items-center gap-3 rounded-2xl border border-indigo-50 p-3.5">
            <Skeleton className="h-11 w-11 rounded-full" />
            <div className="flex-1 space-y-2">
              <Skeleton className="h-3.5 w-1/3" />
              <Skeleton className="h-3 w-1/4" />
            </div>
          </div>
        ) : youtubeAccounts.length > 0 ? (
          <ul className="space-y-2.5">
            {youtubeAccounts.map((acc) => (
              <li
                key={acc.id}
                className="flex items-center justify-between gap-3 rounded-2xl border border-emerald-100 bg-emerald-50/40 p-3.5"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <AccountAvatar url={acc.avatar_url} name={acc.account_name} />
                  <div className="min-w-0">
                    <p className="flex items-center gap-1.5 truncate text-sm font-semibold text-ink">
                      {acc.account_name}
                      <span className="h-2 w-2 shrink-0 rounded-full bg-emerald-500" aria-label="Connected" />
                    </p>
                    <p className="truncate text-xs text-muted">{acc.account_handle}</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void handleDisconnect(acc.id)}
                  disabled={disconnectingId === acc.id}
                  className="btn-ghost shrink-0 px-3 py-1.5 text-xs hover:!border-rose-300 hover:text-rose-600"
                >
                  {disconnectingId === acc.id ? <LoaderCircle size={13} className="animate-spin" /> : null}
                  {disconnectingId === acc.id ? 'Removing…' : 'Disconnect'}
                </button>
              </li>
            ))}
          </ul>
        ) : youtubeOAuthConfigured ? (
          <p className="rounded-2xl bg-indigo-50/60 p-4 text-sm text-muted">
            Connect your channel so Social Studio can upload private, unlisted or public videos for you.
          </p>
        ) : (
          <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
            <p className="font-semibold">Google sign-in isn't set up yet</p>
            <p className="mt-1 text-xs leading-relaxed text-amber-800">
              Add <code className="rounded bg-white px-1">GOOGLE_CLIENT_ID</code> and{' '}
              <code className="rounded bg-white px-1">GOOGLE_CLIENT_SECRET</code> to{' '}
              <code className="rounded bg-white px-1">backend/.env</code> with redirect URI{' '}
              <code className="rounded bg-white px-1">http://localhost:8000/api/oauth/youtube/callback</code>, then
              restart the backend.
            </p>
          </div>
        )}

        {youtubeOAuthConfigured && !firstLoad && (
          <button
            type="button"
            onClick={() => void handleConnect()}
            disabled={connecting}
            className={youtubeAccounts.length > 0 ? 'btn-ghost mt-3 w-full' : 'btn-primary mt-4 w-full sm:w-auto'}
          >
            {connecting ? <LoaderCircle size={15} className="animate-spin" /> : <Plus size={15} />}
            {connecting
              ? 'Opening Google…'
              : youtubeAccounts.length > 0
                ? 'Connect another channel'
                : 'Connect YouTube channel'}
          </button>
        )}
      </section>

      <section aria-labelledby="upcoming-title">
        <h2 id="upcoming-title" className="mb-3 text-xs font-bold uppercase tracking-[0.14em] text-muted">
          Coming soon
        </h2>
        <div className="grid gap-3 sm:grid-cols-2">
          {UPCOMING.map((item) => (
            <div key={item.name} className="card flex items-center gap-3 p-4 opacity-80">
              <PlatformIcon platform={item.platform} size="md" />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold text-ink">{item.name}</p>
                <p className="truncate text-xs text-muted">{item.desc}</p>
              </div>
              <span className="chip shrink-0 bg-slate-100 text-slate-500">Soon</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

export default AccountsPage;
