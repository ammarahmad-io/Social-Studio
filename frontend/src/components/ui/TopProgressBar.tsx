import { useStudioStore } from '../../store/useStudioStore';

/** True while any request the user is waiting on is in flight. */
export function useIsBusy(): boolean {
  return useStudioStore(
    (s) =>
      s.loadingSpecs ||
      s.recentPostsLoading ||
      s.accountsLoading ||
      s.storageLoading ||
      s.searchLoading ||
      s.restoringPostId !== null ||
      s.isResuming ||
      s.isPublishing,
  );
}

/** Thin animated bar pinned to the top of the window, like most large web apps. */
export function TopProgressBar() {
  const busy = useIsBusy();
  return (
    <div
      aria-hidden={!busy}
      role="progressbar"
      aria-label="Loading"
      className={`pointer-events-none fixed inset-x-0 top-0 z-[70] h-[3px] overflow-hidden transition-opacity duration-300 ${
        busy ? 'opacity-100' : 'opacity-0'
      }`}
    >
      <div className="animate-progress h-full w-1/3 rounded-full bg-gradient-to-r from-indigo-500 via-fuchsia-500 to-indigo-400 shadow-[0_0_12px_rgba(124,92,255,0.8)]" />
    </div>
  );
}

export default TopProgressBar;
