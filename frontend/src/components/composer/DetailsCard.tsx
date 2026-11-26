import { Languages, Link2, Plus, X } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { useStudioStore, type ContentLanguage } from '../../store/useStudioStore';

const LANGUAGE_OPTIONS: { value: ContentLanguage; label: string; hint: string }[] = [
  { value: 'auto', label: 'Auto-detect', hint: 'Detect from your audio and notes' },
  { value: 'english', label: 'English', hint: 'English transcription & SEO' },
  { value: 'hinglish', label: 'Hinglish', hint: 'Hindi + English creator mix' },
];

function shortRef(url: string): string {
  try {
    const u = new URL(url);
    const path = u.pathname.length > 18 ? `${u.pathname.slice(0, 18)}…` : u.pathname;
    return `${u.hostname.replace(/^www\./, '')}${path === '/' ? '' : path}`;
  } catch {
    return url;
  }
}

export function DetailsCard() {
  const {
    caption,
    language,
    competitorRefs,
    setCaption,
    setLanguage,
    addCompetitorRef,
    removeCompetitorRef,
  } = useStudioStore();
  const [refInput, setRefInput] = useState('');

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
            placeholder="e.g. Testing 5 budget earbuds under ₹2000. Keep it energetic, mention code TECH20 in the description, and focus on 'best budget earbuds'."
            className="input-light resize-y leading-relaxed"
          />
          <p className="text-[11px] text-muted">Topic, tone, key points, links or a call-to-action. Anything helps.</p>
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
            <span className="flex items-center gap-1.5 text-xs font-semibold text-ink">
              <Link2 size={14} className="text-indigo-500" /> Competitor references
            </span>
            <form onSubmit={handleAddRef} className="flex gap-2">
              <input
                type="url"
                value={refInput}
                onChange={(e) => setRefInput(e.target.value)}
                placeholder="Paste a video or post link"
                aria-label="Competitor reference link"
                className="input-light py-2 text-xs"
              />
              <button type="submit" className="btn-ghost shrink-0 px-3 py-2" aria-label="Add reference">
                <Plus size={16} />
              </button>
            </form>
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
              <p className="text-[11px] text-muted">The AI studies what made these posts work.</p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

export default DetailsCard;
