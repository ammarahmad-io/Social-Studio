import {
  AlertTriangle,
  ArrowRight,
  Check,
  CircleDashed,
  Clock3,
  LoaderCircle,
  Pause,
  Sparkles,
  X,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { describePipelineError } from '../lib/pipelineErrors';
import { placementDisplayName, platformFromKey } from '../lib/platformMeta';
import { useStudioStore } from '../store/useStudioStore';
import type { PipelineStepKey, PipelineStepStatus } from '../types/media';
import { PlatformIcon } from './ui/PlatformIcon';

type TimelineStatus = PipelineStepStatus;

interface TimelineItem {
  key: 'upload' | PipelineStepKey;
  title: string;
  idleHint: string;
  status: TimelineStatus;
  message: string;
}

const STEP_COPY: Record<PipelineStepKey, { title: string; idleHint: string }> = {
  ingesting: { title: 'Analyze media', idleHint: 'Transcribe & understand your content' },
  researching: { title: 'Research playbook', idleHint: 'What works on each platform right now' },
  generating_seo: { title: 'Write & score SEO', idleHint: 'Titles, captions, tags + quality check' },
  human_approval: { title: 'Your approval', idleHint: 'Review & edit before anything goes live' },
};

export function formatElapsed(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const pad = (n: number) => String(n).padStart(2, '0');
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(sec)}` : `${pad(m)}:${pad(sec)}`;
}

function StepIcon({ status }: { status: TimelineStatus }) {
  const base = 'relative z-10 flex h-8 w-8 shrink-0 items-center justify-center rounded-full';
  switch (status) {
    case 'completed':
    case 'skipped':
      return (
        <span className={`${base} bg-emerald-400 text-emerald-950 shadow-[0_0_16px_rgba(52,211,153,0.45)]`}>
          <Check size={16} strokeWidth={3} />
        </span>
      );
    case 'running':
      return (
        <span className={`${base} bg-indigo-500/25 text-indigo-200 ring-2 ring-indigo-400 shadow-[0_0_20px_rgba(124,92,255,0.7)]`}>
          <LoaderCircle size={16} className="animate-spin" />
        </span>
      );
    case 'awaiting':
      return (
        <span className={`${base} bg-amber-400 text-amber-950 shadow-[0_0_16px_rgba(251,191,36,0.45)]`}>
          <Pause size={14} strokeWidth={3} />
        </span>
      );
    case 'halted':
      return (
        <span className={`${base} bg-amber-500/20 text-amber-300 ring-2 ring-amber-400/70`}>
          <AlertTriangle size={14} />
        </span>
      );
    case 'error':
      return (
        <span className={`${base} bg-rose-500/20 text-rose-300 ring-2 ring-rose-400/70`}>
          <X size={14} strokeWidth={3} />
        </span>
      );
    default:
      return (
        <span className={`${base} bg-white/5 text-slate-500 ring-1 ring-white/10`}>
          <CircleDashed size={14} />
        </span>
      );
  }
}

function StatusChip() {
  const status = useStudioStore((s) => s.pipelineStatus);
  const map = {
    idle: { label: 'Ready', cls: 'bg-white/10 text-slate-300' },
    running: { label: 'Live', cls: 'bg-emerald-400/15 text-emerald-300' },
    awaiting_approval: { label: 'Needs review', cls: 'bg-amber-400/15 text-amber-300' },
    approved: { label: 'Approved', cls: 'bg-emerald-400/15 text-emerald-300' },
    halted: { label: 'Needs input', cls: 'bg-amber-400/15 text-amber-300' },
    error: { label: 'Error', cls: 'bg-rose-400/15 text-rose-300' },
  } as const;
  const item = map[status];
  return (
    <span className={`chip ${item.cls}`}>
      <span
        className={`h-1.5 w-1.5 rounded-full bg-current ${status === 'running' ? 'animate-pulse' : ''}`}
      />
      {item.label}
    </span>
  );
}

function ElapsedTimer() {
  const startedAt = useStudioStore((s) => s.pipelineStartedAt);
  const finishedAt = useStudioStore((s) => s.pipelineFinishedAt);
  const isRunning = useStudioStore((s) => s.pipelineStatus === 'running');
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!isRunning) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [isRunning]);

  if (!startedAt) return null;
  const end = isRunning ? now : (finishedAt ?? now);
  return (
    <span className="inline-flex items-center gap-1.5 font-mono text-xs text-slate-300" title="Run time">
      <Clock3 size={13} />
      {formatElapsed((end - startedAt) / 1000)}
    </span>
  );
}

function PipelineErrorBox({ raw }: { raw: string }) {
  const info = describePipelineError(raw);
  return (
    <div className="rounded-2xl border border-rose-400/30 bg-rose-500/10 p-4 text-xs leading-relaxed" role="alert">
      <p className="flex items-center gap-2 text-sm font-semibold text-rose-100">
        <AlertTriangle size={15} className="shrink-0 text-rose-300" /> {info.title}
      </p>
      <p className="mt-1.5 text-rose-100/80">{info.hint}</p>
      {info.details && info.details !== info.title && (
        <details className="mt-2.5 group">
          <summary className="cursor-pointer select-none text-[11px] font-semibold text-rose-200/70 hover:text-rose-100">
            Technical details
          </summary>
          <p className="mt-1.5 max-h-32 overflow-y-auto break-words rounded-xl bg-black/25 p-2.5 font-mono text-[10.5px] text-rose-200/80">
            {info.details}
          </p>
        </details>
      )}
    </div>
  );
}

export function PipelineRunnerPanel() {
  const {
    specs,
    uploading,
    uploadedAssets,
    activePostId,
    pipelineStatus,
    pipelineSteps,
    pipelineMessage,
    pipelineError,
    skippedPlacements,
    pipelineTargets,
    latestContentBrief,
    setWorkspaceView,
    setActivePlacementTab,
  } = useStudioStore();

  const confirmedCount = uploadedAssets.filter((a) => a.upload_status === 'confirmed').length;
  const uploadStatus: TimelineStatus = uploading
    ? 'running'
    : confirmedCount > 0 || activePostId
      ? 'completed'
      : 'pending';

  const items: TimelineItem[] = [
    {
      key: 'upload',
      title: 'Upload',
      idleHint: 'Add a video or images',
      status: uploadStatus,
      message: uploading
        ? 'Uploading & checking your file…'
        : confirmedCount > 0
          ? `${confirmedCount} file${confirmedCount > 1 ? 's' : ''} ready`
          : activePostId
            ? 'Media loaded from saved job'
            : '',
    },
    ...(Object.keys(STEP_COPY) as PipelineStepKey[]).map((key) => ({
      key,
      ...STEP_COPY[key],
      status: pipelineSteps[key].status,
      message: pipelineSteps[key].status === 'pending' ? '' : pipelineSteps[key].message,
    })),
  ];

  const targets = Object.values(pipelineTargets);

  const openTarget = (specKey: string) => {
    setActivePlacementTab(specKey);
    setWorkspaceView('approval');
  };

  return (
    <section className="card-dark space-y-5 p-5 sm:p-6" aria-label="AI pipeline progress">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <h2 className="text-lg font-bold tracking-tight text-white">AI Pipeline Runner</h2>
          <StatusChip />
        </div>
        <ElapsedTimer />
      </div>

      <ol className="relative space-y-1">
        {items.map((item, idx) => {
          const isLast = idx === items.length - 1;
          const lineDone = item.status === 'completed' || item.status === 'skipped';
          return (
            <li key={item.key} className="relative flex gap-3.5 pb-3">
              {!isLast && (
                <span
                  aria-hidden
                  className={`absolute left-[15px] top-8 h-[calc(100%-1.5rem)] w-0.5 rounded-full ${
                    lineDone ? 'bg-emerald-400/60' : 'bg-white/10'
                  }`}
                />
              )}
              <StepIcon status={item.status} />
              <div className="min-w-0 pt-0.5">
                <p
                  className={`text-sm font-semibold ${
                    item.status === 'pending' ? 'text-slate-400' : 'text-white'
                  }`}
                >
                  {item.title}
                </p>
                <p
                  className={`mt-0.5 line-clamp-2 text-xs ${
                    item.status === 'halted' || item.status === 'awaiting'
                      ? 'text-amber-200/90'
                      : item.status === 'error'
                        ? 'text-rose-300'
                        : 'text-slate-400'
                  }`}
                  title={item.message || item.idleHint}
                >
                  {item.message || item.idleHint}
                </p>
              </div>
            </li>
          );
        })}
      </ol>

      {pipelineError && <PipelineErrorBox raw={pipelineError} />}

      {skippedPlacements.length > 0 && pipelineStatus !== 'idle' && (
        <div className="rounded-2xl border border-white/10 bg-white/[0.05] p-3 text-xs leading-relaxed text-slate-300" role="note">
          {skippedPlacements.map((s) => (
            <p key={s.spec_key}>
              <span className="font-semibold text-slate-100">Skipped {s.label}</span>: your media can't be posted
              there. <span className="text-slate-400">{s.issues.join(' ')}</span>
            </p>
          ))}
        </div>
      )}

      {pipelineStatus === 'halted' && pipelineMessage && (
        <div className="rounded-2xl border border-amber-400/30 bg-amber-500/10 p-3 text-xs leading-relaxed text-amber-100">
          <p className="font-semibold text-amber-200">The AI needs a bit more from you</p>
          <p className="mt-1">{pipelineMessage}</p>
          <p className="mt-2 text-amber-200/70">Add a note in “Notes for the AI”, then start again.</p>
        </div>
      )}

      {pipelineStatus === 'awaiting_approval' && (
        <div className="space-y-3 rounded-2xl border border-amber-400/25 bg-amber-400/10 p-4">
          <p className="text-sm font-semibold text-amber-100">Your posts are ready for review</p>
          {targets.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {targets.map((t) => (
                <button
                  key={t.spec_key}
                  type="button"
                  onClick={() => openTarget(t.spec_key)}
                  className="inline-flex items-center gap-1.5 rounded-full bg-white/10 py-1 pl-1 pr-2.5 text-[11px] font-medium text-slate-100 transition hover:bg-white/20"
                >
                  <PlatformIcon platform={platformFromKey(t.spec_key, specs[t.spec_key])} size="xs" />
                  {placementDisplayName(t.spec_key, specs[t.spec_key])}
                  <span className={t.seo_score >= 85 ? 'text-emerald-300' : 'text-amber-300'}>
                    {t.seo_score}
                  </span>
                </button>
              ))}
            </div>
          )}
          <button
            type="button"
            onClick={() => setWorkspaceView('approval')}
            className="btn-primary w-full"
          >
            Review in Approval Studio <ArrowRight size={16} />
          </button>
        </div>
      )}

      {pipelineStatus === 'approved' && (
        <div className="space-y-3 rounded-2xl border border-emerald-400/25 bg-emerald-400/10 p-4">
          <p className="text-sm font-semibold text-emerald-200">Approved: ready to publish</p>
          <button
            type="button"
            onClick={() => setWorkspaceView('approval')}
            className="btn-primary w-full"
          >
            Go to publishing <ArrowRight size={16} />
          </button>
        </div>
      )}

      {latestContentBrief ? (
        <div className="rounded-2xl border border-white/10 bg-white/[0.04] p-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Sparkles size={16} className="text-indigo-300" />
            AI Insight
          </div>
          <p className="mt-2 line-clamp-4 text-xs leading-relaxed text-slate-300">
            {latestContentBrief.core_thesis}
          </p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {[latestContentBrief.niche_category, latestContentBrief.tone, latestContentBrief.target_audience]
              .filter(Boolean)
              .slice(0, 3)
              .map((tag) => (
                <span
                  key={tag}
                  className="max-w-full truncate rounded-full bg-indigo-400/15 px-2.5 py-0.5 text-[11px] font-medium text-indigo-200"
                  title={tag}
                >
                  {tag}
                </span>
              ))}
          </div>
        </div>
      ) : (
        pipelineStatus === 'idle' && (
          <div className="rounded-2xl border border-dashed border-white/10 p-4 text-xs leading-relaxed text-slate-400">
            <div className="mb-1 flex items-center gap-2 font-semibold text-slate-200">
              <Sparkles size={14} className="text-indigo-300" /> How it works
            </div>
            Upload your media, pick platforms, and press <span className="text-white">Start AI Analysis</span>.
            You'll review and edit everything before it's published.
          </div>
        )
      )}
    </section>
  );
}

export default PipelineRunnerPanel;
