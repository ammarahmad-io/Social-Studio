export const API_BASE: string =
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000';

const APP_PASSWORD_KEY = 'social_studio_app_password';

export function getAppPassword(): string {
  try {
    return localStorage.getItem(APP_PASSWORD_KEY) ?? '';
  } catch {
    return '';
  }
}

export function setAppPassword(password: string): void {
  try {
    localStorage.setItem(APP_PASSWORD_KEY, password);
  } catch {
    /* ignore storage errors */
  }
}

export function clearAppPassword(): void {
  try {
    localStorage.removeItem(APP_PASSWORD_KEY);
  } catch {
    /* ignore storage errors */
  }
}

/** Appends ?token=<password> for browser requests that can't send custom headers (EventSource, img/video). */
export function withAuthQuery(url: string): string {
  const password = getAppPassword();
  if (!password) return url;
  const sep = url.includes('?') ? '&' : '?';
  return `${url}${sep}token=${encodeURIComponent(password)}`;
}

function formatDetail(detail: unknown): string {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (typeof d === 'object' && d && 'msg' in d ? String((d as { msg: unknown }).msg) : String(d)))
      .join('; ');
  }
  if (detail && typeof detail === 'object') {
    const { message, issues } = detail as { message?: string; issues?: Record<string, string> };
    const issueText = issues ? Object.values(issues).join(' ') : '';
    return [message, issueText].filter(Boolean).join(' ');
  }
  return 'Request failed';
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const password = getAppPassword();
  if (password && !headers.has('X-App-Password')) {
    headers.set('X-App-Password', password);
  }
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      message = formatDetail(body?.detail ?? body) || message;
    } catch {
      /* non-JSON error body */
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}
