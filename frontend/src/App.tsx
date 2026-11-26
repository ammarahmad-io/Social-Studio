import { useEffect, useState, type FormEvent } from 'react';
import { AccountsDrawer } from './components/AccountsDrawer';
import { ApprovalStudio } from './components/approval/ApprovalStudio';
import { ImageIngestPanel } from './components/ImageIngestPanel';
import { PipelineRunnerPanel } from './components/PipelineRunnerPanel';
import { RecentJobsDrawer } from './components/RecentJobsDrawer';
import { ResearchPanel } from './components/ResearchPanel';
import { SearchSettingsDrawer } from './components/SearchSettingsDrawer';
import { SEOStrategyPanel } from './components/SEOStrategyPanel';
import { StorageSettingsDrawer } from './components/StorageSettingsDrawer';
import { UploadZone } from './components/UploadZone';
import { VideoIngestPanel } from './components/VideoIngestPanel';
import {
  createEmptyDraft,
  useStudioStore,
  type ContentLanguage,
} from './store/useStudioStore';
import type { PlatformPlacementSpec, PostType } from './types/specs';

const LANGUAGE_OPTIONS: { value: ContentLanguage; label: string; hint: string }[] = [
  { value: 'auto', label: 'Auto-Detect', hint: 'Detect from audio/notes' },
  { value: 'english', label: 'English', hint: 'English transcription & SEO' },
  { value: 'hinglish', label: 'Hinglish', hint: 'Hindi + English creator mix' },
];

const POST_TYPE_OPTIONS: { value: PostType; label: string; subtitle: string }[] = [
  { value: 'short_video', label: 'Short / Reel', subtitle: 'Vertical 9:16 ≤ 3m' },
  { value: 'long_video', label: 'Long Video', subtitle: 'YouTube / FB / TT' },
  { value: 'image_carousel', label: 'Image / Carousel', subtitle: '1–20 photos' },
];

function formatDurationBadge(seconds?: number | null): string | null {
  if (!seconds) return null;
  if (seconds >= 3600) return `up to ${Math.round(seconds / 3600)}h`;
  if (seconds >= 60) return `max ${Math.round(seconds / 60)}m`;
  return `max ${seconds}s`;
}

function summarizeSpecRules(spec: PlatformPlacementSpec): string {
  const parts: string[] = [];
  if (spec.image && spec.video && spec.document) parts.push('Image/Video/PDF');
  else if (spec.image && spec.video) parts.push('Image/Video');
  else if (spec.video) parts.push('Video');
  else if (spec.image) parts.push('Image');
  else if (spec.document) parts.push('PDF');

  const ratios = spec.video?.recommended_aspect_ratios ?? spec.image?.recommended_aspect_ratios;
  if (ratios?.length) parts.push(ratios.slice(0, 2).join(', '));

  const dur = formatDurationBadge(spec.video?.max_duration_sec);
  if (dur) parts.push(dur);

  if (spec.supports_carousel) parts.push(`Carousel (${spec.max_media_items})`);

  return parts.join(' · ');
}

export function App() {
  const {
    workspaceView,
    setWorkspaceView,
    specs,
    postType,
    selectedPlacements,
    activePlacementTab,
    caption,
    language,
    competitorRefs,
    platformDrafts,
    pipelineTargets,
    pipelineStatus,
    loadingSpecs,
    error,
    storageSettings,
    storageNotice,
    searchSettings,
    recentPosts,
    connectedAccounts,
    oauthNotice,
    setPostType,
    setCaption,
    setLanguage,
    addCompetitorRef,
    removeCompetitorRef,
    setActivePlacementTab,
    updatePlatformDraft,
    togglePlacement,
    fetchSpecs,
    fetchStorageSettings,
    fetchSearchSettings,
    fetchRecentPosts,
    fetchConnectedAccounts,
    setStorageNotice,
    setOauthNotice,
  } = useStudioStore();

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [searchDrawerOpen, setSearchDrawerOpen] = useState(false);
  const [accountsDrawerOpen, setAccountsDrawerOpen] = useState(false);
  const [jobsDrawerOpen, setJobsDrawerOpen] = useState(false);
  const [manualControlsOpen, setManualControlsOpen] = useState(false);
  const [refsOpen, setRefsOpen] = useState(false);
  const [refInput, setRefInput] = useState('');

  useEffect(() => {
    fetchSpecs();
    fetchStorageSettings();
    fetchSearchSettings();
    void fetchRecentPosts();
    void fetchConnectedAccounts();

    // Handle OAuth callback query parameters cleanly
    const params = new URLSearchParams(window.location.search);
    const oauthProvider = params.get('oauth_provider');
    const oauthStatus = params.get('oauth_status');
    const oauthError = params.get('oauth_error');
    if (oauthProvider && oauthStatus) {
      if (oauthStatus === 'connected') {
        setOauthNotice({
          type: 'success',
          message: `Connected ${oauthProvider.toUpperCase()} account successfully!`,
        });
        void fetchConnectedAccounts();
      } else {
        setOauthNotice({
          type: 'error',
          message: oauthError || `Failed to connect ${oauthProvider} account.`,
        });
      }
      window.history.replaceState({}, document.title, window.location.pathname);
    }
  }, [
    fetchSpecs,
    fetchStorageSettings,
    fetchSearchSettings,
    fetchRecentPosts,
    fetchConnectedAccounts,
    setOauthNotice,
  ]);

  // Auto-dismiss fallback notices
  useEffect(() => {
    if (!storageNotice) return;
    const timer = window.setTimeout(() => setStorageNotice(null), 8000);
    return () => window.clearTimeout(timer);
  }, [storageNotice, setStorageNotice]);

  const specEntries = Object.entries(specs);
  const isR2 = storageSettings?.preferred_provider === 'r2';

  const currentTabKey =
    selectedPlacements.includes(activePlacementTab)
      ? activePlacementTab
      : selectedPlacements[0] ?? '';
  const currentSpec = currentTabKey ? specs[currentTabKey] : undefined;
  const currentDraft = (currentTabKey && platformDrafts[currentTabKey]) || createEmptyDraft();
  const isYouTubeTab = currentSpec?.platform === 'youtube';
  const hasApprovalTargets =
    Object.keys(pipelineTargets).length > 0 ||
    pipelineStatus === 'awaiting_approval' ||
    pipelineStatus === 'approved';

  const handleAddRef = (e: FormEvent) => {
    e.preventDefault();
    if (!refInput.trim()) return;
    addCompetitorRef(refInput);
    setRefInput('');
  };

  return (
    <div className="min-h-screen bg-slate-950 p-6 text-slate-100 md:p-10">
      <div className="mx-auto max-w-6xl space-y-8">
        <header className="flex flex-col gap-4 border-b border-slate-800 pb-6 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-white">Social Studio</h1>
            <p className="text-sm text-slate-400">
              AI SEO workflow, multi-platform media preflight &amp; publishing studio
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {hasApprovalTargets && (
              <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900 p-1 text-xs">
                <button
                  type="button"
                  onClick={() => setWorkspaceView('composer')}
                  className={`rounded-md px-3 py-1.5 font-semibold transition ${
                    workspaceView === 'composer'
                      ? 'bg-indigo-600 text-white shadow'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  Composer
                </button>
                <button
                  type="button"
                  onClick={() => setWorkspaceView('approval')}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 font-semibold transition ${
                    workspaceView === 'approval'
                      ? 'bg-indigo-600 text-white shadow'
                      : 'text-slate-300 hover:text-white'
                  }`}
                >
                  <span>Approval Studio</span>
                  {pipelineStatus === 'awaiting_approval' && (
                    <span className="h-2 w-2 rounded-full bg-amber-400" />
                  )}
                  {pipelineStatus === 'approved' && (
                    <span className="h-2 w-2 rounded-full bg-emerald-400" />
                  )}
                </button>
              </div>
            )}

            <button
              type="button"
              onClick={() => setJobsDrawerOpen(true)}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-slate-200 hover:border-indigo-500"
            >
              <span className="text-slate-400">Recent Jobs</span>
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${
                  recentPosts.some((p) => p.status === 'awaiting_approval')
                    ? 'bg-amber-500/15 text-amber-300 ring-amber-500/40'
                    : 'bg-slate-800 text-slate-300 ring-slate-700'
                }`}
              >
                {recentPosts.length}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setAccountsDrawerOpen(true)}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-slate-200 hover:border-indigo-500"
            >
              <span className="text-slate-400">Accounts</span>
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${
                  connectedAccounts.length > 0
                    ? 'bg-emerald-500/15 text-emerald-300 ring-emerald-500/40'
                    : 'bg-slate-800 text-slate-400 ring-slate-700'
                }`}
              >
                {connectedAccounts.length}
              </span>
              <span aria-hidden>⚙</span>
            </button>

            <button
              type="button"
              onClick={() => setSearchDrawerOpen(true)}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-slate-200 hover:border-indigo-500"
            >
              <span className="text-slate-400">Search:</span>
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${
                  searchSettings?.preferred_provider === 'tavily'
                    ? 'bg-emerald-500/10 text-emerald-300 ring-emerald-500/30'
                    : searchSettings?.preferred_provider === 'off'
                      ? 'bg-slate-800 text-slate-400 ring-slate-700'
                      : 'bg-indigo-500/10 text-indigo-300 ring-indigo-500/30'
                }`}
              >
                {searchSettings
                  ? searchSettings.preferred_provider === 'tavily'
                    ? 'Tavily Cloud'
                    : searchSettings.preferred_provider === 'off'
                      ? 'Off'
                      : 'Wigolo Local'
                  : '…'}
              </span>
              <span aria-hidden>⚙</span>
            </button>

            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-slate-200 hover:border-indigo-500"
            >
              <span className="text-slate-400">Storage:</span>
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${
                  isR2
                    ? 'bg-orange-500/10 text-orange-300 ring-orange-500/30'
                    : 'bg-sky-500/10 text-sky-300 ring-sky-500/30'
                }`}
              >
                {storageSettings ? (isR2 ? 'Cloudflare R2' : 'Local Host') : '…'}
              </span>
              <span aria-hidden>⚙</span>
            </button>
          </div>
        </header>

        {error && (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-300">
            Backend notice: {error}. Start FastAPI on port 8000 to load live platform specs.
          </div>
        )}

        {oauthNotice && (
          <div
            className={`flex items-center justify-between gap-3 rounded-lg border p-3.5 text-sm ${
              oauthNotice.type === 'success'
                ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-200'
                : 'border-rose-500/40 bg-rose-500/15 text-rose-200'
            }`}
          >
            <span>{oauthNotice.message}</span>
            <button
              type="button"
              onClick={() => setOauthNotice(null)}
              className="text-xs opacity-80 hover:opacity-100"
            >
              ✕
            </button>
          </div>
        )}

        {workspaceView === 'approval' ? (
          <ApprovalStudio onOpenAccounts={() => setAccountsDrawerOpen(true)} />
        ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            {/* 0. Smart Post Type Selector (LangGraph Stage 2 Ingestion Router) */}
            <section className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold text-white">Post Format (Ingestion Subgraph)</h2>
                  <p className="text-xs text-slate-400">
                    Auto-detected when you drop a file, or switch manually to filter compatible placements.
                  </p>
                </div>
                <span className="rounded-full bg-indigo-500/10 px-2.5 py-0.5 text-[11px] font-medium text-indigo-300">
                  Subgraph: {postType}
                </span>
              </div>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                {POST_TYPE_OPTIONS.map((item) => {
                  const active = postType === item.value;
                  return (
                    <button
                      key={item.value}
                      type="button"
                      onClick={() => setPostType(item.value)}
                      className={`rounded-lg border p-2.5 text-left transition ${
                        active
                          ? 'border-indigo-500 bg-indigo-500/15 text-white'
                          : 'border-slate-800 bg-slate-950/60 text-slate-300 hover:border-slate-700'
                      }`}
                    >
                      <div className="text-xs font-semibold">{item.label}</div>
                      <div className="mt-0.5 text-[11px] text-slate-400">{item.subtitle}</div>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* 1. Media Upload & Preflight */}
            <UploadZone />

            {/* 2. Your Thoughts / Instructions for AI + Language + Competitor Refs */}
            <section className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/60 p-6">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-base font-semibold text-white">
                      Your Thoughts &amp; AI Workflow Instructions
                    </h2>
                    <span className="rounded-full bg-slate-800 px-2 py-0.5 text-[11px] text-slate-400">
                      Optional
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs text-slate-400">
                    Share anything the AI workflow should keep in mind (topic notes, key hooks, promo links, tone, or call-to-action).
                  </p>
                </div>

                {/* Language Selector */}
                <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-1">
                  {LANGUAGE_OPTIONS.map((opt) => {
                    const active = language === opt.value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        title={opt.hint}
                        onClick={() => setLanguage(opt.value)}
                        className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                          active
                            ? 'bg-indigo-600 text-white shadow'
                            : 'text-slate-400 hover:text-slate-200'
                        }`}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <textarea
                value={caption}
                onChange={(e) => setCaption(e.target.value)}
                rows={4}
                placeholder="e.g., This video covers our 3-day trip to Hunza. Keep the tone energetic, include our discount code TRAVEL20 in the description, and focus SEO keywords on budget travel..."
                className="w-full rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />

              {/* Expandable Competitor / Reference URLs */}
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/50 p-3">
                <button
                  type="button"
                  onClick={() => setRefsOpen((prev) => !prev)}
                  className="flex w-full items-center justify-between text-left text-xs font-medium text-slate-300 hover:text-white"
                >
                  <span>
                    Competitor / Reference URLs (Optional)
                    {competitorRefs.length > 0 && (
                      <span className="ml-2 rounded-full bg-indigo-500/20 px-2 py-0.5 text-[11px] text-indigo-300">
                        {competitorRefs.length} added
                      </span>
                    )}
                  </span>
                  <span className="text-slate-500">{refsOpen ? '▴ Hide' : '▾ Add links'}</span>
                </button>

                {refsOpen && (
                  <div className="mt-3 space-y-3">
                    <form onSubmit={handleAddRef} className="flex gap-2">
                      <input
                        type="url"
                        value={refInput}
                        onChange={(e) => setRefInput(e.target.value)}
                        placeholder="https://www.youtube.com/watch?v=... or competitor post link"
                        className="flex-1 rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                      />
                      <button
                        type="submit"
                        className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
                      >
                        + Add URL
                      </button>
                    </form>

                    {competitorRefs.length > 0 && (
                      <ul className="flex flex-wrap gap-2">
                        {competitorRefs.map((url) => (
                          <li
                            key={url}
                            className="inline-flex max-w-full items-center gap-2 rounded-md border border-slate-800 bg-slate-900 px-2.5 py-1 text-xs text-slate-300"
                          >
                            <span className="truncate max-w-xs" title={url}>
                              {url}
                            </span>
                            <button
                              type="button"
                              onClick={() => removeCompetitorRef(url)}
                              className="text-slate-500 hover:text-rose-400"
                              aria-label="Remove reference URL"
                            >
                              ✕
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>
            </section>

            {/* 3. Stage 4 Unified AI Pipeline & Durable HITL Approval Gate */}
            <PipelineRunnerPanel />

            {/* Manual Step-by-Step Controls Accordion (Stage 2 / 3A / 3B) */}
            <section className="rounded-xl border border-slate-800/80 bg-slate-900/40">
              <button
                type="button"
                onClick={() => setManualControlsOpen((prev) => !prev)}
                className="flex w-full items-center justify-between px-5 py-3.5 text-left text-xs font-semibold text-slate-300 hover:text-white"
              >
                <span>
                  Manual Step-by-Step Controls (Stage 2 Ingestion · Stage 3A Playbook · Stage 3B Strategist)
                </span>
                <span className="text-slate-500">
                  {manualControlsOpen ? '▴ Hide manual controls' : '▾ Expand manual controls'}
                </span>
              </button>
              {manualControlsOpen && (
                <div className="space-y-4 border-t border-slate-800/80 p-4">
                  <VideoIngestPanel />
                  <ImageIngestPanel />
                  <ResearchPanel />
                  <SEOStrategyPanel />
                </div>
              )}
            </section>

            {/* 4. Per-Platform Tabbed Output & SEO Editor */}
            <section className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/60 p-6">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <h2 className="text-base font-semibold text-white">
                    Per-Platform Copy &amp; SEO Output
                  </h2>
                  <p className="text-xs text-slate-400">
                    Each selected placement gets its own tailored title, caption/description, and hashtags checked against that platform&apos;s limit.
                  </p>
                </div>
                {currentSpec && caption.trim() && !currentDraft.caption && (
                  <button
                    type="button"
                    onClick={() =>
                      updatePlatformDraft(currentTabKey, { caption: caption.trim() })
                    }
                    className="self-start rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-indigo-500 hover:text-white"
                  >
                    Copy thoughts into {currentSpec.label}
                  </button>
                )}
              </div>

              {selectedPlacements.length === 0 ? (
                <p className="rounded-lg border border-dashed border-slate-800 p-6 text-center text-xs text-slate-400">
                  Select at least one placement on the right to preview or edit platform-specific copy.
                </p>
              ) : (
                <>
                  {/* Placement Tabs */}
                  <div className="flex flex-wrap gap-1.5 border-b border-slate-800 pb-3">
                    {selectedPlacements.map((key) => {
                      const spec = specs[key];
                      if (!spec) return null;
                      const draft = platformDrafts[key] ?? createEmptyDraft();
                      const over = draft.caption.length > spec.max_caption_length;
                      const isActive = key === currentTabKey;
                      return (
                        <button
                          key={key}
                          type="button"
                          onClick={() => setActivePlacementTab(key)}
                          className={`inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                            isActive
                              ? 'bg-indigo-600 text-white'
                              : 'border border-slate-800 bg-slate-950 text-slate-300 hover:border-slate-700'
                          }`}
                        >
                          <span>{spec.label}</span>
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] ${
                              over
                                ? 'bg-rose-500/20 text-rose-200'
                                : isActive
                                  ? 'bg-indigo-800/70 text-indigo-100'
                                  : 'bg-slate-900 text-slate-400'
                            }`}
                          >
                            {draft.caption.length}/{spec.max_caption_length}
                          </span>
                        </button>
                      );
                    })}
                  </div>

                  {/* Active Placement Fields */}
                  {currentSpec && (
                    <div className="space-y-4 pt-1">
                      {isYouTubeTab && (
                        <div className="space-y-1.5">
                          <div className="flex items-center justify-between text-xs">
                            <label className="font-medium text-slate-300">
                              YouTube Video Title
                            </label>
                            <span
                              className={
                                currentDraft.title.length > (currentSpec.max_title_length ?? 100)
                                  ? 'font-semibold text-rose-400'
                                  : 'text-slate-400'
                              }
                            >
                              {currentDraft.title.length}/{currentSpec.max_title_length ?? 100}
                            </span>
                          </div>
                          <input
                            type="text"
                            value={currentDraft.title}
                            onChange={(e) =>
                              updatePlatformDraft(currentTabKey, { title: e.target.value })
                            }
                            placeholder={`SEO title for ${currentSpec.label}...`}
                            className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                          />
                        </div>
                      )}

                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <label className="font-medium text-slate-300">
                            {isYouTubeTab
                              ? 'YouTube Description'
                              : `${currentSpec.label} Caption`}
                          </label>
                          <span
                            className={
                              currentDraft.caption.length > currentSpec.max_caption_length
                                ? 'font-semibold text-rose-400'
                                : 'text-slate-400'
                            }
                          >
                            {currentDraft.caption.length} / {currentSpec.max_caption_length} chars
                          </span>
                        </div>
                        <textarea
                          rows={4}
                          value={currentDraft.caption}
                          onChange={(e) =>
                            updatePlatformDraft(currentTabKey, { caption: e.target.value })
                          }
                          placeholder={`AI-generated or custom caption for ${currentSpec.label} (max ${currentSpec.max_caption_length} characters)...`}
                          className="w-full rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                        />
                      </div>

                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <label className="font-medium text-slate-300">
                            Hashtags / SEO Tags
                          </label>
                          <span className="text-slate-400">
                            Max {currentSpec.max_hashtags} tags
                          </span>
                        </div>
                        <input
                          type="text"
                          value={currentDraft.hashtags.join(' ')}
                          onChange={(e) =>
                            updatePlatformDraft(currentTabKey, {
                              hashtags: e.target.value
                                .split(/\s+/)
                                .map((t) => t.trim())
                                .filter(Boolean),
                            })
                          }
                          placeholder="#travel #vlog #hunza"
                          className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                        />
                      </div>
                    </div>
                  )}
                </>
              )}
            </section>
          </div>

          {/* Right Column: Target Placements */}
          <section className="h-fit space-y-4 rounded-xl border border-slate-800 bg-slate-900/60 p-6">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-white">Target Placements</h2>
              <span className="rounded-full bg-indigo-500/10 px-2.5 py-0.5 text-xs font-medium text-indigo-300">
                {selectedPlacements.length} selected
              </span>
            </div>
            <p className="text-xs text-slate-400">
              Choose where this post will be published. Placements supporting{' '}
              <span className="font-medium text-indigo-300">{postType}</span> are highlighted.
            </p>

            {loadingSpecs ? (
              <p className="text-sm text-slate-400">Loading platform specs...</p>
            ) : specEntries.length === 0 ? (
              <p className="text-xs text-slate-400">
                No specs loaded yet. Connect the FastAPI server (`GET /api/platform-specs`).
              </p>
            ) : (
              <div className="space-y-2.5">
                {specEntries.map(([key, spec]) => {
                  const active = selectedPlacements.includes(key);
                  const draftLen = platformDrafts[key]?.caption.length ?? 0;
                  const overLimit = draftLen > spec.max_caption_length;
                  const supportsPostType = spec.supported_post_types?.includes(postType) ?? true;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => togglePlacement(key)}
                      className={`w-full rounded-lg border p-3 text-left transition ${
                        active
                          ? supportsPostType
                            ? 'border-indigo-500 bg-indigo-500/10'
                            : 'border-amber-500/60 bg-amber-500/10'
                          : supportsPostType
                            ? 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
                            : 'border-slate-900 bg-slate-950/30 opacity-60 hover:opacity-90'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-medium text-white">{spec.label}</span>
                        <span
                          className={`text-xs ${
                            overLimit
                              ? 'font-semibold text-rose-400'
                              : active
                                ? 'text-indigo-300'
                                : 'text-slate-500'
                          }`}
                        >
                          {draftLen > 0
                            ? `${draftLen}/${spec.max_caption_length}`
                            : `Max ${spec.max_caption_length} chars`}
                        </span>
                      </div>
                      <div className="mt-1 flex items-center justify-between gap-2">
                        <p className="text-[11px] text-slate-400">{summarizeSpecRules(spec)}</p>
                        {!supportsPostType && active && (
                          <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                            Mismatch: {postType}
                          </span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </section>
        </div>
        )}
      </div>

      {storageNotice && (
        <div className="fixed bottom-6 right-6 z-30 flex max-w-sm items-start gap-3 rounded-lg border border-amber-500/30 bg-slate-900 p-4 text-sm text-amber-200 shadow-xl">
          <span>{storageNotice}</span>
          <button
            type="button"
            onClick={() => setStorageNotice(null)}
            className="text-amber-400 hover:text-white"
          >
            ✕
          </button>
        </div>
      )}

      <StorageSettingsDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} />
      <SearchSettingsDrawer open={searchDrawerOpen} onClose={() => setSearchDrawerOpen(false)} />
      <AccountsDrawer open={accountsDrawerOpen} onClose={() => setAccountsDrawerOpen(false)} />
      <RecentJobsDrawer open={jobsDrawerOpen} onClose={() => setJobsDrawerOpen(false)} />
    </div>
  );
}

export default App;
