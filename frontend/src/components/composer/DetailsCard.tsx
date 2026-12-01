import { AlertTriangle, Languages, Link2, Plus, X } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { MAX_COMPETITOR_REFS, shortRef } from '../../lib/competitorRefs';
import { SavedCompetitorsPicker } from './SavedCompetitorsPicker';
import { useStudioStore, type ContentLanguage } from '../../store/useStudioStore';

const LANGUAGE_OPTIONS: { value: ContentLanguage; label: string; hint: string }[] = [
  { value: 'auto', label: 'Auto-detect', hint: 'Detect from your audio and notes' },
  { value: 'english', label: 'English', hint: 'English transcription & SEO' },
  { value: 'hinglish', label: 'Hinglish', hint: 'Hindi + English creator mix' },
];

export function DetailsCard() {
  const {
    caption,
    language,
    competitorRefs,
    searchSettings,
    setCaption,
    setLanguage,
    addCompetitorRef,
    removeCompetitorRef,
    setWorkspaceView,
  } = useStudioStore();
  const [refInput, setRefInput] = useState('');
  const refsFull = competitorRefs.length >= MAX_COMPETITOR_REFS;
  const searchOff = searchSettings?.preferred_provider === 'off';

  const handleAddRef = (e: FormEvent) => {
    e.preventDefault();
    if (!refInput.trim()) return;
    addCompetitorRef(refInput);
    setRefInput('');
  };

  return (
    <section className="card p-5 sm:p-6" aria-labelledby="details-title">
      <h2 id="details-title" className="card-title mb-4 flex items-center gap-2.5">
        <span className="step-num">4</span> Guide the AI <span className="text-xs font-medium text-muted">(optional)</span>
      </h2>

      <div className="grid gap-5 lg:grid-cols-5">
        <div className="space-y-1.5 lg:col-span-3">
          <label htmlFor="ai-notes" className="flex items-center justify-between text-xs font-semibold text-ink">
            Notes for the AI
            <span className="font-normal text-muted">{caption.length} chars</span>
          </label>
          <textarea
            id="ai-notes"
            value={caption}
            onChange={(e) => setCaption(e.target.value)}
            rows={5}
            placeholder={
              'e.g. My focus is the price comparison, not the unboxing. Keep it energetic and mention code TECH20.\nTitle: "I Tested 5 Budget Earbuds Under ₹2000"'
            }
            className="input-light resize-y leading-relaxed"
          />
          <p className="text-[11px] text-muted">
            Your focus comes first: the AI centres the title and description on it. For an exact title, write{' '}
            <code className="rounded bg-indigo-50 px-1 text-indigo-700">Title: "…"</code>. Leave empty to let the AI decide.
          </p>
        </div>

        <div className="space-y-5 lg:col-span-2">
          <div className="space-y-1.5">
            <span className="flex items-center gap-1.5 text-xs font-semibold text-ink">
              <Languages size={14} className="text-indigo-500" /> Content language
            </span>
            <div role="radiogroup" aria-label="Content language" className="grid grid-cols-3 gap-1 rounded-2xl bg-indigo-50/80 p-1">
              {LANGUAGE_OPTIONS.map((opt) => {
                const active = language === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    title={opt.hint}
                    onClick={() => setLanguage(opt.value)}
                    className={`rounded-xl px-2 py-2 text-xs font-semibold transition ${
                      active ? 'bg-white text-indigo-600 shadow-sm' : 'text-muted hover:text-ink'
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-1.5">
            <span className="flex items-center justify-between text-xs font-semibold text-ink">
              <span className="flex items-center gap-1.5">
                <Link2 size={14} className="text-indigo-500" /> Competitor references
              </span>
              <span className={`font-normal ${refsFull ? 'text-indigo-600' : 'text-muted'}`}>
                {competitorRefs.length}/{MAX_COMPETITOR_REFS}
              </span>
            </span>
            <form onSubmit={handleAddRef} className="flex gap-2">
              <input
                type="url"
                value={refInput}
                onChange={(e) => setRefInput(e.target.value)}
                placeholder={refsFull ? `Max ${MAX_COMPETITOR_REFS} links` : 'Paste a video or post link'}
                aria-label="Competitor reference link"
                disabled={refsFull}
                className="input-light py-2 text-xs disabled:cursor-not-allowed disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={refsFull}
                className="btn-ghost shrink-0 px-3 py-2 disabled:cursor-not-allowed disabled:opacity-50"
                aria-label="Add reference"
              >
                <Plus size={16} />
              </button>
            </form>
            {searchOff && (
              <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-2.5 py-2 text-[11px] text-amber-900">
                <AlertTriangle size={13} className="mt-0.5 shrink-0 text-amber-600" />
                <p>
                  Web Search is off, so these links won't be read.{' '}
                  <button
                    type="button"
                    onClick={() => setWorkspaceView('search')}
                    className="font-semibold text-amber-800 underline hover:text-amber-950"
                  >
                    Turn it on
                  </button>
                </p>
              </div>
            )}
            {competitorRefs.length > 0 ? (
              <ul className="flex flex-wrap gap-1.5">
                {competitorRefs.map((url) => (
                  <li
                    key={url}
                    className="chip max-w-full bg-indigo-50 text-indigo-700"
                    title={url}
                  >
                    <span className="truncate">{shortRef(url)}</span>
                    <button
                      type="button"
                      onClick={() => removeCompetitorRef(url)}
                      className="text-indigo-400 hover:text-rose-500"
                      aria-label={`Remove ${url}`}
                    >
                      <X size={12} />
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[11px] text-muted">
                Up to {MAX_COMPETITOR_REFS} links. The AI studies how these posts are packaged (titles, hooks, hashtags).
              </p>
            )}
          </div>

          <SavedCompetitorsPicker />
        </div>
      </div>
    </section>
  );
}

export default DetailsCard;
