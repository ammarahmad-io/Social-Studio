/** Must match RESEARCH_MAX_REFERENCE_URLS in backend/app/config.py. */
export const MAX_COMPETITOR_REFS = 3;

/** "youtube.com/watch?v=abc…" style short label for a pasted link. */
export function shortRef(url: string): string {
  try {
    const u = new URL(url);
    const rest = `${u.pathname}${u.search}`;
    const path = rest.length > 22 ? `${rest.slice(0, 22)}…` : rest;
    return `${u.hostname.replace(/^www\./, '')}${path === '/' ? '' : path}`;
  } catch {
    return url;
  }
}
