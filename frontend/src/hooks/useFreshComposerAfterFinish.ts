import { useEffect } from 'react';
import { useStudioStore } from '../store/useStudioStore';

/**
 * Opening the Composer after a job is approved/published starts a clean post.
 * The finished job stays in Recent Jobs and can be reopened any time.
 * Jobs still awaiting review are left alone so their progress stays visible.
 */
export function useFreshComposerAfterFinish(): void {
  const workspaceView = useStudioStore((s) => s.workspaceView);
  const pipelineStatus = useStudioStore((s) => s.pipelineStatus);
  const isPublishing = useStudioStore((s) => s.isPublishing);
  const startNewPost = useStudioStore((s) => s.startNewPost);

  useEffect(() => {
    if (workspaceView === 'composer' && pipelineStatus === 'approved' && !isPublishing) {
      startNewPost();
    }
  }, [workspaceView, pipelineStatus, isPublishing, startNewPost]);
}

export default useFreshComposerAfterFinish;
