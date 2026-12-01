import { create } from 'zustand';
import { apiFetch } from '../lib/api';
import type { CompetitorChannel, CompetitorsListResponse } from '../types/media';

interface CompetitorsState {
  competitors: CompetitorChannel[];
  has_api_key: boolean;
  max_saved: number;
  max_per_run: number;
  cache_hours: number;
  loaded: boolean;
  loading: boolean;
  /** Channel ids the creator unticked in the composer for the next run. */
  excludedForRun: string[];

  fetchCompetitors: () => Promise<void>;
  /** Returns an error message, or null on success. */
  addCompetitor: (channel: string) => Promise<string | null>;
  setEnabled: (id: string, enabled: boolean) => Promise<string | null>;
  refreshCompetitor: (id: string) => Promise<string | null>;
  removeCompetitor: (id: string) => Promise<string | null>;
  toggleForRun: (id: string) => void;
}

const errorText = (err: unknown) => (err instanceof Error ? err.message : String(err));

function replace(list: CompetitorChannel[], updated: CompetitorChannel): CompetitorChannel[] {
  return list.map((c) => (c.id === updated.id ? updated : c));
}

/** Saved competitor channels (stay until removed). Kept separate from the main studio store. */
export const useCompetitorsStore = create<CompetitorsState>()((set, get) => ({
  competitors: [],
  has_api_key: true,
  max_saved: 5,
  max_per_run: 3,
  cache_hours: 24,
  loaded: false,
  loading: false,
  excludedForRun: [],

  fetchCompetitors: async () => {
    set({ loading: true });
    try {
      const data = await apiFetch<CompetitorsListResponse>('/api/competitors');
      set({ ...data, loaded: true, loading: false });
    } catch {
      set({ loading: false, loaded: true });
    }
  },

  addCompetitor: async (channel) => {
    try {
      const created = await apiFetch<CompetitorChannel>('/api/competitors', {
        method: 'POST',
        body: JSON.stringify({ channel: channel.trim() }),
      });
      set({ competitors: [...get().competitors, created] });
      return null;
    } catch (err) {
      return errorText(err);
    }
  },

  setEnabled: async (id, enabled) => {
    try {
      const updated = await apiFetch<CompetitorChannel>(`/api/competitors/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ enabled }),
      });
      set({ competitors: replace(get().competitors, updated) });
      return null;
    } catch (err) {
      return errorText(err);
    }
  },

  refreshCompetitor: async (id) => {
    try {
      const updated = await apiFetch<CompetitorChannel>(`/api/competitors/${id}/refresh`, { method: 'POST' });
      set({ competitors: replace(get().competitors, updated) });
      return null;
    } catch (err) {
      return errorText(err);
    }
  },

  removeCompetitor: async (id) => {
    try {
      await apiFetch(`/api/competitors/${id}`, { method: 'DELETE' });
      set({
        competitors: get().competitors.filter((c) => c.id !== id),
        excludedForRun: get().excludedForRun.filter((x) => x !== id),
      });
      return null;
    } catch (err) {
      return errorText(err);
    }
  },

  toggleForRun: (id) => {
    const excluded = get().excludedForRun;
    set({ excludedForRun: excluded.includes(id) ? excluded.filter((x) => x !== id) : [...excluded, id] });
  },
}));

/** Channel ids to send with a run: enabled ones the creator didn't untick, capped per run. */
export function runCompetitorIds(competitors: CompetitorChannel[], excluded: string[], maxPerRun: number): string[] {
  return competitors
    .filter((c) => c.enabled && !excluded.includes(c.id))
    .slice(0, maxPerRun)
    .map((c) => c.id);
}
