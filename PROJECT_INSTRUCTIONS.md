# Social Studio (`13_Social_studio`) — Master Project Instructions & Architecture

## 1. Project Vision & Core User Flow
**Social Studio** is an AI-powered, multi-platform content analysis, competitor research, SEO generation, and publishing studio built with **FastAPI, LangGraph, Neon PostgreSQL, Cloudflare R2 (with Local Host fallback), and React 19**.

### End-to-End User Journey
1. **Configure & Select:** User selects one or more target platforms (YouTube, LinkedIn, Instagram, Facebook, TikTok, X), selects the post type (Long Video, Short/Reel, Single Image, Carousel, PDF Document), selects content language (`english`, `hinglish`, or `auto`), and optionally adds competitor handles or saved Swipe Files.
2. **Upload & Pre-Flight:** User drops media files. Files upload directly to **Cloudflare R2** (user-configurable) or **Local Host** (`./tmp_uploads`), with automatic two-layer fallback to Local Host if R2 fails. Pure-Python `ffprobe` / `Pillow` pre-flight validation runs immediately (including automatic PNG/WebP → JPEG conversion for Instagram Feed).
3. **AI Ingestion (LangGraph Stage 2):** Media routes by `post_type` into a reusable ingestion subgraph:
   - **Images / Carousels / PDFs** → Vision LLM (OCR, narrative arc, alt-text).
   - **Videos** → FFmpeg 16 kHz mono audio extraction → Language-Aware ASR Router (`Shruti` for Hinglish; `Parakeet TDT v3` / `Moonshine` for English; `Whisper` / Cloud fallback) → **LLM Quality Gate** (proceed, retry once with a fallback ASR model, or switch to FFmpeg Keyframes + Vision LLM for silent/music-only B-roll).
   - Every branch outputs one normalized Pydantic **`ContentBrief`**.
4. **Competitor Research, SEO & Critic Loop (LangGraph Stage 3):** Pulls competitor benchmarks (YouTube Data API v3 outlier analysis + Swipe Files/web trends for walled-garden platforms), drafts platform-tailored SEO packages via structured Pydantic output, and validates hard platform limits deterministically in Python + rubric scoring via LLM (up to 2 self-correction loops).
5. **Human-in-the-Loop Approval Studio (Stages 4–5):** Graph pauses cleanly at `interrupt()` with durable `PostgresSaver` checkpointing in Neon. Live progress streams via FastAPI SSE to a React split-screen Approval Studio where the user inspects platform mockups, edits titles/chapters/captions/tags, and clicks **Approve & Publish** (`Command(resume=...)`).
6. **Multi-Platform Publishing (Stage 6):** Modular `BasePublisher` adapters publish to connected accounts using encrypted OAuth tokens, storing published URLs and allowing independent per-platform retries via `PostTarget`.

---

## 2. Tech Stack

| Layer | Technology |
|---|---|
| **Backend API** | Python 3.14 (`uv`), FastAPI, Uvicorn, Pydantic v2, Pydantic Settings, SSE (`StreamingResponse`) |
| **Database** | Neon PostgreSQL, SQLAlchemy 2.0 (`psycopg` 3, `pool_pre_ping=True`, `pool_recycle=300`), PostgreSQL `JSONB` |
| **Agent Orchestration** | LangGraph, LangChain, `langgraph-checkpoint-postgres` (`PostgresSaver`), LangSmith (observability) |
| **Media Processing** | FFmpeg / `ffprobe`, Pillow, PyMuPDF (`pymupdf`) |
| **Local ASR Engine** | `cactus-compute` (Udgam Labs `Shruti` for Hinglish), `onnx-asr[cpu,hub]` (NVIDIA `nemo-parakeet-tdt-0.6b-v3` + Silero VAD + timestamps, OpenAI Whisper ONNX fallback), optional `moonshine-voice` |
| **Storage & Security** | Cloudflare R2 (`boto3` S3v4 with `request_checksum_calculation="when_required"`), Local Host `./tmp_uploads` fallback, Fernet encryption (`cryptography`) |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS v4 (`@tailwindcss/vite`), Zustand, React Router, Lucide React |

---

## 3. Target Monorepo Structure

```text
13_Social_studio/
├── PROJECT_INSTRUCTIONS.md
├── backend/
│   ├── .env                          # DATABASE_URL (Neon), ENCRYPTION_KEY, LLM keys, optional R2 keys
│   ├── pyproject.toml                # uv dependencies
│   ├── tmp_uploads/                  # Local Host media storage & fallback directory (gitignored)
│   └── app/
│       ├── main.py                   # FastAPI entrypoint, CORS, router registration
│       ├── config.py                 # Pydantic Settings loader
│       ├── specs/
│       │   ├── registry.py           # [DONE] Single source of truth for platform & format rules
│       │   └── outputs.py            # [STAGE 3] Platform-specific Pydantic SEO output schemas
│       ├── db/
│       │   ├── session.py            # [DONE] Neon-safe SQLAlchemy engine & get_db
│       │   └── models.py             # [DONE] Core ORM models (+ Stage 3 competitor/swipe tables)
│       ├── services/
│       │   ├── storage.py            # [DONE] Dual R2/Local router, Fernet encryption, presigning
│       │   ├── preflight.py          # [DONE] Dual-source ffprobe/Pillow validator + JPEG converter
│       │   ├── asr_router.py         # [STAGE 2] FFmpeg audio strip + Shruti/Parakeet/Moonshine/Whisper
│       │   └── competitor_yt.py      # [STAGE 3] YouTube Data API v3 outlier analyzer & 24h cache
│       ├── graphs/
│       │   ├── state.py              # [STAGE 2] ContentBrief & UnifiedPostState
│       │   ├── ingestion/            # [STAGE 2] 4 subgraphs (long_video, short_video, image_carousel, pdf_doc)
│       │   ├── research/             # [STAGE 3] YouTube API + Swipe Files/Web fallback subgraph
│       │   ├── strategy.py           # [STAGE 3] Spec-driven Strategist + Deterministic/LLM Critic loop
│       │   └── parent.py             # [STAGE 4] Master graph + PostgresSaver + interrupt() HITL gate
│       ├── publishers/               # [STAGE 6] BasePublisher + YouTube, LinkedIn, Meta, TikTok adapters
│       └── api/
│           ├── specs.py              # [DONE] GET /api/platform-specs
│           ├── storage.py            # [DONE] GET/PUT /api/storage/settings, POST /test-r2
│           ├── uploads.py            # [DONE] /presign, /fallback-local, /local/{id}, /confirm
│           ├── posts.py              # [STAGE 2/4] Create post, trigger graph, SSE stream, resume HITL
│           └── oauth.py              # [STAGE 6] Connect accounts & refresh tokens
└── frontend/
    └── src/
        ├── App.tsx                   # [DONE] Shell + Composer + UploadZone + StorageSettingsDrawer
        ├── types/specs.ts            # [DONE] TypeScript interfaces matching backend registry
        ├── lib/upload.ts             # [DONE] Resilient R2-to-Local fallback uploader
        ├── store/useStudioStore.ts   # [DONE] Zustand state (+ Stage 5 SSE & HITL draft state)
        └── components/
            ├── StorageSettingsDrawer.tsx  # [DONE] R2/Local toggle, encrypted save, Test Connection
            ├── UploadZone.tsx             # [DONE] Drag-drop uploader + preflight pass/fail badges
            ├── PipelineTracker.tsx        # [STAGE 5] Live LangGraph SSE progress stepper
            ├── ApprovalStudio.tsx         # [STAGE 5] Split-screen platform mockups + schema editor
            └── AccountsPanel.tsx          # [STAGE 6] Connected OAuth accounts & expiry warnings
```

---

## 4. Database Schema (Neon PostgreSQL)

### Currently Implemented (5 Tables)
1. **`social_accounts`**: Connected OAuth accounts (`platform`, `account_handle`, `external_account_id`, Fernet-encrypted access/refresh tokens, `token_expires_at`, unique constraint on `platform + external_account_id`).
2. **`storage_settings`**: Singleton workspace storage config (`preferred_provider` `"local"|"r2"`, `auto_fallback_to_local`, R2 bucket/account ID, Fernet-encrypted R2 access/secret keys).
3. **`media_assets`**: Uploaded files (`object_key`, `storage_provider`, `sort_order`, `mime_type`, `file_size_bytes`, `width`, `height`, `duration_sec`, `fps`, `upload_status`, `preflight_report` `JSONB`, `post_id`).
4. **`posts`**: Master post/campaign record (`title`, `master_caption`, `post_type`, `status`, `scheduled_at`, `thread_id`, `language`, `content_brief` `JSONB`, `competitor_refs` `JSONB`).
5. **`post_targets`**: Per-platform target rows (`post_id`, `social_account_id`, `spec_key`, `custom_caption`, `generated_metadata` `JSONB`, `seo_score`, `publish_status`, `external_post_id`, `published_url`, `error_message`).

### Planned Additions
- **Stage 3:** `competitor_cache` (24–48h YouTube outlier stats cache) and `swipe_files` (saved high-performing posts for LinkedIn/IG/TikTok/X).
- **Stage 4:** LangGraph `PostgresSaver` checkpoint tables (auto-created via `.setup()`).

---

## 5. Non-Negotiable Architecture & Engineering Rules

1. **Two-Axis Decoupling (Never Hardcode Platform × Format Graphs):**
   - Route **Ingestion** strictly by `post_type` (4 reusable subgraphs returning identical `ContentBrief` JSON).
   - Drive **Validation, SEO Generation, and Publishing** from `registry.py` (`PlatformSpec`) so adding a new platform never breaks core workflows.
2. **Storage Resilience:**
   - Every `MediaAsset` permanently records its own `storage_provider` (`"r2"` or `"local"`). Always resolve files through `storage.get_readable_source(asset, cfg)` so downstream FFmpeg, Pillow, ASR, and Publishers stay storage-agnostic.
   - Never buffer video uploads in FastAPI RAM; use presigned `PUT` for R2 and chunked streaming (`request.stream()`) for local uploads.
3. **Language-Aware ASR & Non-Repeating Quality Gate:**
   - Route video audio by `Post.language`:
     - `hinglish` → `Shruti` (`cactus-compute`), fallback to multilingual `onnx-asr` / cloud audio.
     - `english` → `Parakeet TDT v3` (`onnx-asr` + Silero VAD for videos > 20–30s, yielding timestamps for YouTube chapters) or `Moonshine`.
     - `auto` → `Parakeet TDT v3` / `Whisper` (`onnx-asr`).
   - **LLM Quality Gate rule:** Never re-run the exact same ASR model on the same audio. Output one of three branches: `good` (proceed to `ContentBrief`), `bad_transcript` (retry once with a *different* fallback ASR model), or `no_speech` (switch to FFmpeg keyframes + Vision LLM for silent/music-only videos).
4. **Code for Rules, LLMs for Judgment:**
   - The Critic node must run deterministic Python checks first (e.g., YouTube description ≤ 5,000 UTF-8 bytes, YouTube tags ≤ 500 chars total, LinkedIn ≤ 3,000 chars, TikTok ≤ 2,200 UTF-16 runes, ascending `00:00` chapter timestamps) before LLM quality scoring. Cap self-correction loops at 2 revisions.
5. **LangGraph Durable Execution & Interrupt Safety:**
   - Compile all child subgraphs with `checkpointer=None` so they automatically inherit the parent graph's `PostgresSaver`.
   - Use `interrupt(payload, response_schema=ActiveOutputSchema)` inside a dedicated `human_approval` node. Because LangGraph re-executes the interrupted node from line 1 on resume, **never place DB writes, LLM calls, or external API calls above `interrupt()`**.
   - Resume paused graphs strictly with `Command(resume=edited_payload)` using the exact same `thread_id`.
   - Emit live UI progress via `get_stream_writer()` and stream to React over SSE with `subgraphs=True`.
6. **Real-World Social Platform API Constraints:**
   - **YouTube:** Use `playlistItems.list` + bulk video stats (never burn `search.list` quota) for competitors; use resumable `videos.insert` (100/day upload bucket) with explicit `hasPaidProductPlacement`; Shorts are auto-detected (vertical/square ≤ 3 min).
   - **LinkedIn:** Use `/rest/posts` with required `Linkedin-Version: YYYYMM` and `X-Restli-Protocol-Version: 2.0.0` headers; start with personal posting (`w_member_social`) and surface a UI reminder before 60-day tokens expire.
   - **Instagram / Facebook:** Require Business/Creator accounts or Facebook Pages and publicly reachable HTTPS URLs (R2 required for live Meta publishing); IG Feed requires JPEG (handled automatically in `preflight.py`).
   - **TikTok:** Always call `/creator_info/query` before showing approval controls; default unaudited apps to `MEDIA_UPLOAD` (creator inbox draft) rather than public `DIRECT_POST`.
7. **Security:**
   - Never return decrypted OAuth tokens or R2 secret keys from any API endpoint. Never commit `.env` or `tmp_uploads/`.

---

## 6. Six-Stage Implementation Roadmap

### Stage 1 — Foundation, Neon DB, Specs, Storage & Preflight ✅ *(Complete — Ready for Smoke Test)*
- Monorepo setup, `registry.py`, Neon-safe `session.py`, 5 ORM models (`models.py`), Fernet-encrypted R2 + Local Host storage with 2-layer fallback (`storage.py`, `api/storage.py`, `api/uploads.py`), dual-source `ffprobe`/`Pillow`/PDF preflight + auto-JPEG (`preflight.py`), and React `StorageSettingsDrawer` + `UploadZone` + Smart `PostType` selector.
- **Exit Gate:** Verify Neon tables exist, upload 1 PNG + 1 MP4 via browser, confirm preflight badges & storage fallback work.

### Stage 2 — LangGraph Media Ingestion Subgraphs ✅ *(100% Complete — Video + Image/Carousel)*
- Built `graphs/state.py` (`ContentBrief`, `VideoIngestionState`, `ImageIngestionState`).
- Built `services/llm.py` (3-layer rate-limited Agnes AI `agnes-3.0-flash` + Groq `openai/gpt-oss-120b` / `qwen/qwen3.8-27b` failover), `services/transcriber.py` (FFmpeg 16 kHz mono MP3 + Groq Whisper), and `services/vision_prep.py` (1280px Pillow JPEG base64 prep).
- Built `graphs/ingestion/video.py` (Workflow 2B: FFmpeg → Whisper → LLM Quality Gate with non-repeating accurate retry & 0-token `no_speech` guard) and `graphs/ingestion/image_carousel.py` (Workflow 2A: direct 1-call for 1–3 images; 3-slide batched Vision + text synthesis for 4+ slides).
- Exposed `POST /api/ingest/video` and `POST /api/ingest/images` saving `Post.content_brief` in Neon, with `VideoIngestPanel` & `ImageIngestPanel` evaluation UIs and 12 mocked/CI-safe pytest tests.
- *v1 Scope Note:* LinkedIn is **Image / Multi-Image Carousel only (up to 20 images)** for v1; **PDF Document** ingestion (`pdf_doc`) is deferred to **v1.1**.

### Stage 3 — Competitor Research, SEO Strategist & Critic Loop ✅ *(100% Complete — Workflows 3A + 3B)*
- **Workflow 3A (Web Research Layer):** Added `search_settings` table (Fernet-encrypted Tavily key + Wigolo Local REST), `Post.research_context`, `services/search_provider.py` (bidirectional auto-fallback), `api/search.py`, `graphs/research/web_research.py` (UTC-date-grounded Query Planner → Search/Fetch → Packaging-Only Research Synthesizer), `api/research.py`, `SearchSettingsDrawer.tsx`, and `ResearchPanel.tsx`.
- **Workflow 3B (Spec-Driven SEO Strategist & Hybrid Critic):** Added `specs/outputs.py` (platform-specific Pydantic SEO schemas), `graphs/strategy.py` (deterministic Python checks for UTF-8 bytes, TikTok UTF-16 runes, X 280 chars, YouTube 500-char tags & ascending `00:00` chapters + Agnes rubric Critic capped at 2 revisions), `api/strategy.py` (`POST /api/strategy/generate` saving `PostTarget.generated_metadata` & `seo_score`), `SEOStrategyPanel.tsx` auto-populating the Per-Platform Editor, and 24 passing CI-safe pytest unit tests.

### Stage 4 — Durable Checkpointing, HITL Interrupts & FastAPI SSE *(Next)*
- Assemble `graphs/parent.py` with `PostgresSaver` connected to Neon.
- Add dedicated `human_approval` node using `interrupt(..., response_schema=...)`.
- Build SSE endpoint (`GET /api/posts/{post_id}/stream` with `subgraphs=True`), state recovery endpoint (`GET /api/posts/{post_id}/state`), and resume endpoint (`POST /api/posts/{post_id}/resume` with `Command(resume=...)`).
- **Exit Gate:** Start a job, stream events to `__interrupt__`, restart FastAPI, and resume cleanly from Neon without losing state.

### Stage 5 — Adaptive React Approval Studio
- Add `PipelineTracker.tsx` consuming FastAPI SSE live step messages.
- Build split-screen `ApprovalStudio.tsx`:
  - Left pane: Live platform preview (YouTube mobile title cut-off, LinkedIn 3-line "...see more" fold, 9:16 Reels/TikTok safe-zone) + Competitor Outliers drawer.
  - Right pane: Schema-driven metadata editor with live byte/character/rune counters, clickable `00:00` chapters, tag chips, and Approve / Regenerate buttons.
- Add job history dashboard to reopen any `awaiting_approval` post.
- **Exit Gate:** Full browser run from drag-and-drop upload → live agent progress → editing generated SEO → approving into a mock publisher.

### Stage 6 — OAuth & Live Multi-Platform Publishers
- Implement `BasePublisher` (`upload_media`, `create_post`, `poll_status`) and encrypted OAuth flows.
- Roll out adapters in order of lowest API friction:
  1. **YouTube** (Long-Form + Shorts via resumable `videos.insert` + `thumbnails.set`).
  2. **LinkedIn** (Personal profile via `/rest/posts`, Images/Videos/Documents/MultiImage APIs + 60-day token warning).
  3. **Meta** (Instagram & Facebook Pages via R2 HTTPS URLs + container flow).
  4. **TikTok** (`/creator_info/query` + `MEDIA_UPLOAD` inbox draft mode).
- **v1.1 Upgrade:** Multi-platform **Repurpose Mode** using LangGraph `Send` to run ingestion once and fan out SEO generation + publishing to multiple `PostTarget` placements in parallel.

---

## 7. Instructions for AI Coding Assistants Working on This Repo
- Always read `backend/app/specs/registry.py` and `backend/app/db/models.py` before adding routes, graph nodes, or UI forms.
- Keep all business logic modular: API routes stay thin; heavy lifting lives in `services/`, `graphs/`, and `publishers/`.
- Never add new hardcoded platform limits in frontend components or prompts—read them from `PlatformSpec`.
- After every task or stage change, run backend syntax/import/unit verification and `npm run build` in `frontend/`, then commit and push the verified changes to GitHub (`origin main`).
