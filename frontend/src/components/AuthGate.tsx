import { Lock } from 'lucide-react';
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { API_BASE, clearAppPassword, getAppPassword, setAppPassword } from '../lib/api';

type AuthState = 'checking' | 'locked' | 'unlocked';

export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>('checking');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function checkAuth() {
      try {
        const res = await fetch(`${API_BASE}/health`);
        if (!res.ok) {
          if (!cancelled) setState('unlocked');
          return;
        }
        const data = (await res.json()) as { auth_required?: boolean };
        if (!data.auth_required) {
          if (!cancelled) setState('unlocked');
          return;
        }

        const saved = getAppPassword();
        if (saved) {
          const verify = await fetch(`${API_BASE}/api/auth/verify`, {
            method: 'POST',
            headers: { 'X-App-Password': saved },
          });
          if (verify.ok) {
            if (!cancelled) setState('unlocked');
            return;
          }
          clearAppPassword();
        }
        if (!cancelled) setState('locked');
      } catch {
        // Backend offline — let App render its normal offline banner
        if (!cancelled) setState('unlocked');
      }
    }

    void checkAuth();
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const verify = await fetch(`${API_BASE}/api/auth/verify`, {
        method: 'POST',
        headers: { 'X-App-Password': password },
      });
      if (!verify.ok) {
        setError('Wrong password. Please try again.');
        return;
      }
      setAppPassword(password);
      setState('unlocked');
    } catch {
      setError('Could not reach the studio server.');
    } finally {
      setSubmitting(false);
    }
  }

  if (state === 'checking') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
        Connecting to Social Studio...
      </div>
    );
  }

  if (state === 'locked') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
        <form
          onSubmit={handleSubmit}
          className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-sm"
        >
          <div className="mb-4 flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <Lock size={20} />
            </span>
            <div>
              <h1 className="text-base font-bold text-slate-900">Social Studio</h1>
              <p className="text-xs text-slate-500">Enter your studio password to continue</p>
            </div>
          </div>

          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
            autoFocus
            required
            className="mb-3 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
          />

          {error && <p className="mb-3 text-xs font-medium text-rose-600">{error}</p>}

          <button
            type="submit"
            disabled={submitting || !password}
            className="w-full rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {submitting ? 'Checking...' : 'Unlock Studio'}
          </button>
        </form>
      </div>
    );
  }

  return <>{children}</>;
}
