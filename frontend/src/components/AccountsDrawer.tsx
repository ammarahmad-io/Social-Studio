import { useEffect, useState } from 'react';
import { useStudioStore } from '../store/useStudioStore';

interface AccountsDrawerProps {
  open: boolean;
  onClose: () => void;
}

export function AccountsDrawer({ open, onClose }: AccountsDrawerProps) {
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

  useEffect(() => {
    if (open) {
      void fetchConnectedAccounts();
    }
  }, [open, fetchConnectedAccounts]);

  if (!open) return null;

  const youtubeAccounts = connectedAccounts.filter((a) => a.platform === 'youtube');

  const handleDisconnect = async (accountId: string) => {
    setDisconnectingId(accountId);
    await disconnectAccount(accountId);
    setDisconnectingId(null);
  };

  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <button
        type="button"
        aria-label="Close"
        className="absolute inset-0 bg-[#120f26]/45 backdrop-blur-sm"
        onClick={onClose}
      />
      <div className="relative z-50 flex h-full w-full max-w-md flex-col border-l border-white/10 bg-gradient-to-b from-[#1c1838] to-[#120f24] sm:rounded-l-[2rem] shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
          <div>
            <h2 className="text-base font-semibold text-white">Connected Accounts</h2>
            <p className="text-xs text-slate-400">
              Link the channels you publish to. Tokens are encrypted and refreshed automatically.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-800 px-2.5 py-1 text-xs text-slate-400 hover:border-slate-700 hover:text-white"
          >
            ✕
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-6">
          {accountsError && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
              {accountsError}
            </div>
          )}

          {/* YouTube Channel Card (Stage 6A) */}
          <section className="space-y-3 rounded-xl border border-rose-500/30 bg-slate-950/70 p-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-rose-600/20 text-sm text-rose-400">
                  ▶
                </span>
                <div>
                  <h3 className="text-sm font-semibold text-white">YouTube Channel</h3>
                  <p className="text-[11px] text-slate-400">Long-Form &amp; YouTube Shorts</p>
                </div>
              </div>
              <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300 ring-1 ring-emerald-500/30">
                Stage 6A Live
              </span>
            </div>

            {youtubeAccounts.length > 0 ? (
              <div className="space-y-2.5">
                {youtubeAccounts.map((acc) => (
                  <div
                    key={acc.id}
                    className="flex items-center justify-between gap-3 rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3"
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      {acc.avatar_url ? (
                        <img
                          src={acc.avatar_url}
                          alt={acc.account_name}
                          className="h-9 w-9 shrink-0 rounded-full border border-slate-700 object-cover"
                        />
                      ) : (
                        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-rose-600 text-xs font-bold text-white">
                          YT
                        </div>
                      )}
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <p className="truncate text-xs font-semibold text-white">
                            {acc.account_name}
                          </p>
                          <span className="inline-block h-2 w-2 shrink-0 rounded-full bg-emerald-400" />
                        </div>
                        <p className="truncate text-[11px] text-slate-400">{acc.account_handle}</p>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => void handleDisconnect(acc.id)}
                      disabled={disconnectingId === acc.id}
                      className="shrink-0 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] font-medium text-slate-300 hover:border-rose-500/60 hover:text-rose-300 disabled:opacity-50"
                    >
                      {disconnectingId === acc.id ? 'Removing…' : 'Disconnect'}
                    </button>
                  </div>
                ))}

                <button
                  type="button"
                  onClick={() => void startYouTubeOAuth()}
                  disabled={!youtubeOAuthConfigured}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 py-1.5 text-xs font-medium text-slate-300 hover:border-indigo-500 hover:text-white disabled:opacity-40"
                >
                  + Connect Another YouTube Channel
                </button>
              </div>
            ) : youtubeOAuthConfigured ? (
              <div className="space-y-2.5">
                <p className="text-xs text-slate-400">
                  Authorize Social Studio to upload private, unlisted, or public videos directly to your YouTube channel.
                </p>
                <button
                  type="button"
                  onClick={() => void startYouTubeOAuth()}
                  className="w-full rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white shadow transition hover:bg-rose-500"
                >
                  Connect YouTube Channel
                </button>
              </div>
            ) : (
              <div className="space-y-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                <p className="font-semibold">Google OAuth credentials not configured</p>
                <p className="text-[11px] text-amber-100/80">
                  Add <code className="rounded bg-slate-950 px-1">GOOGLE_CLIENT_ID</code> and{' '}
                  <code className="rounded bg-slate-950 px-1">GOOGLE_CLIENT_SECRET</code> to{' '}
                  <code className="rounded bg-slate-950 px-1">backend/.env</code> (redirect URI:{' '}
                  <code className="rounded bg-slate-950 px-1">
                    http://localhost:8000/api/oauth/youtube/callback
                  </code>
                  ), then restart FastAPI.
                </p>
              </div>
            )}
          </section>

          {/* Upcoming Stage 6B & 6C Adapters */}
          <div className="space-y-2.5">
            <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Upcoming Adapters
            </h3>
            {[
              { name: 'LinkedIn', desc: 'Personal Profile & Multi-Image Carousels', badge: 'Workflow 6B' },
              { name: 'Instagram & Facebook', desc: 'Business/Creator Reels & Feed via Meta API', badge: 'Workflow 6C' },
              { name: 'TikTok', desc: 'Creator Inbox Draft & Direct Video Post', badge: 'Workflow 6C' },
            ].map((item) => (
              <div
                key={item.name}
                className="flex items-center justify-between rounded-xl border border-slate-800/80 bg-slate-950/40 p-3.5 opacity-75"
              >
                <div>
                  <p className="text-xs font-semibold text-slate-200">{item.name}</p>
                  <p className="text-[11px] text-slate-500">{item.desc}</p>
                </div>
                <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-[10px] font-medium text-slate-400">
                  {item.badge}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="border-t border-slate-800 px-6 py-3">
          <button
            type="button"
            onClick={() => void fetchConnectedAccounts()}
            disabled={accountsLoading}
            className="w-full rounded-lg border border-slate-800 bg-slate-950 py-2 text-xs font-medium text-slate-300 hover:border-indigo-500 hover:text-white disabled:opacity-50"
          >
            {accountsLoading ? 'Refreshing…' : '↻ Refresh Accounts'}
          </button>
        </div>
      </div>
    </div>
  );
}

export default AccountsDrawer;
