import type { WorkspaceView } from '../store/useStudioStore';

/** URL path for every page, so the browser back button and refresh work like a normal site. */
export const VIEW_PATHS: Record<WorkspaceView, string> = {
  composer: '/',
  approval: '/approval',
  publish: '/publish',
  jobs: '/jobs',
  accounts: '/accounts',
  competitors: '/settings/competitors',
  storage: '/settings/storage',
  search: '/settings/search',
};

export const VIEW_TITLES: Record<WorkspaceView, string> = {
  composer: 'Composer',
  approval: 'Approval Studio',
  publish: 'Publish',
  jobs: 'Recent Jobs',
  accounts: 'Accounts',
  competitors: 'Competitors',
  storage: 'Storage',
  search: 'Web Search',
};

export function viewToPath(view: WorkspaceView): string {
  return VIEW_PATHS[view];
}

export function pathToView(pathname: string): WorkspaceView {
  const clean = pathname.replace(/\/+$/, '') || '/';
  const match = (Object.entries(VIEW_PATHS) as [WorkspaceView, string][]).find(([, path]) => path === clean);
  return match ? match[0] : 'composer';
}
