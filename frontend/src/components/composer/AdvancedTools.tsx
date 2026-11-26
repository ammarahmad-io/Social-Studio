import { ChevronDown, SlidersHorizontal } from 'lucide-react';
import { useState } from 'react';
import { ImageIngestPanel } from '../ImageIngestPanel';
import { ResearchPanel } from '../ResearchPanel';
import { SEOStrategyPanel } from '../SEOStrategyPanel';
import { VideoIngestPanel } from '../VideoIngestPanel';
import { ManualCopyEditor } from './ManualCopyEditor';

/** Power-user tools: run each pipeline stage by hand. Collapsed by default. */
export function AdvancedTools() {
  const [open, setOpen] = useState(false);

  return (
    <section className={open ? 'card-dark overflow-hidden' : 'card overflow-hidden'}>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-3 px-5 py-4 text-left sm:px-6"
      >
        <span className="flex items-center gap-3">
          <span
            className={`flex h-9 w-9 items-center justify-center rounded-xl ${
              open ? 'bg-white/10 text-indigo-200' : 'bg-indigo-50 text-indigo-500'
            }`}
          >
            <SlidersHorizontal size={18} />
          </span>
          <span>
            <span className={`block text-sm font-bold ${open ? 'text-white' : 'text-ink'}`}>
              Advanced: run steps manually
            </span>
            <span className={`block text-xs ${open ? 'text-slate-400' : 'text-muted'}`}>
              Ingestion, research and SEO strategist one at a time, plus a raw copy editor.
            </span>
          </span>
        </span>
        <ChevronDown
          size={18}
          className={`shrink-0 transition ${open ? 'rotate-180 text-slate-300' : 'text-muted'}`}
        />
      </button>

      {open && (
        <div className="space-y-4 border-t border-white/10 p-4 sm:p-5">
          <VideoIngestPanel />
          <ImageIngestPanel />
          <ResearchPanel />
          <SEOStrategyPanel />
          <ManualCopyEditor />
        </div>
      )}
    </section>
  );
}

export default AdvancedTools;
