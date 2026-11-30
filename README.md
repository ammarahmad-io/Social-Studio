<div align="center">

# 🎬 Social Studio

**Upload one video or image set → get platform-ready titles, captions, hashtags & chapters for every network → approve → publish.**

An open-source, self-hosted AI content studio for creators. It watches your media, researches how top posts in your niche are packaged, writes copy tailored to each platform's rules, grades its own work, and waits for your approval before anything goes live.

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?logo=langchain&logoColor=white)
![React](https://img.shields.io/badge/React_19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

<a href="docs/demo.mp4"><img src="docs/screenshots/composer.png" alt="Social Studio composer" width="100%"></a>

**[▶ Watch the 2-minute demo](docs/demo.mp4)**: upload → AI analysis → review → publish to YouTube

</div>

---

## Why Social Studio?

Posting the same video to YouTube, Shorts, Reels, TikTok, LinkedIn and X means rewriting the title, caption, hashtags and description six times, each with different length limits, hashtag rules and conventions. Generic AI writers make things worse: they invent facts, stuff hashtags, and ignore platform limits.

Social Studio is built around one rule: **facts come from your media, style comes from research.**

- 🎧 **It understands your media first.** Transcribes video audio (Whisper), reads images and their on-screen text (vision), and builds a factual *Content Brief*. The AI can only say what's actually in your video or your notes.
- 🔎 **It researches how to package it.** Live web search builds an SEO & packaging playbook for your niche and platforms (title formulas, hook patterns, hashtag strategy, things to avoid), cached for 7 days to save credits.
- 🧑‍🤝‍🧑 **It learns from competitors, without copying them.** Paste up to 3 top-performing posts; the AI studies *how* they're packaged (title shape, hook, CTA placement), never *what* they say.
- ✍️ **It writes per platform, then grades itself.** A writer AI drafts copy for each placement; a critic AI scores it out of 100 on a transparent rubric, and hard rules enforced in code (length limits, hashtag counts, YouTube chapter rules, no invented links) force rewrites.
- ✅ **You stay in control.** The pipeline pauses for human approval. Edit anything, ask for changes in plain English, or regenerate, then publish.

## Features

| | |
|---|---|
| **Multi-platform copy** | YouTube (long-form & Shorts), Instagram (Feed & Reels), TikTok, Facebook (Post & Reels), LinkedIn, X. Each with its own schema and limits |
| **Media understanding** | Video audio transcription (Groq Whisper), vision analysis for image carousels, English / Hinglish / auto language |
| **Upload preflight** | Checks resolution, aspect ratio, duration, file size and format against each platform *before* you spend AI credits |
| **SEO research** | Wigolo (free, local) or Tavily (cloud) web search with automatic fallback, plus a 7-day shared playbook cache |
| **Competitor analysis** | Per-link status (read ✓ / couldn't read ✗ / skipped) so you know exactly what the AI used |
| **Self-grading** | Score breakdown per category (Hook & title 30 · Discoverability 25 · Formatting 25 · Factual accuracy 20) with the critic's reasoning |
| **Approval studio** | Live platform previews (mobile/desktop), inline editing with live limit checks, chapter seeking, "ask the AI for changes" |
| **Durable pipeline** | LangGraph with a Postgres checkpointer: close the tab mid-run and resume later from Recent Jobs |
| **Publishing** | One-click YouTube publishing via OAuth (private / unlisted / public) |
| **Bring your own storage** | Local disk or Cloudflare R2; secrets encrypted at rest |

## Screenshots

| AI pipeline running live | Approval Studio |
|---|---|
| ![Pipeline runner](docs/screenshots/pipeline.png) | ![Approval Studio](docs/screenshots/approval.png) |
| Each stage streams in real time, with an *AI Insight* summary of what it understood. | Live platform preview, inline editing with limit checks, and the score breakdown with the critic's reasoning. |

| Publish | |
|---|---|
| ![Publish page](docs/screenshots/publish.png) | Pick visibility, publish to every approved platform, and get the live links back. |

## How it works

```mermaid
flowchart LR
    A[Upload media<br/>+ notes + competitor links] --> B[Preflight<br/>platform checks]
    B --> C[Ingestion<br/>Whisper + vision → Content Brief]
    C --> D[Research<br/>web search → SEO playbook]
    D --> E[Writer<br/>per-platform drafts]
    E --> F{Critic<br/>score + hard rules}
    F -- fails --> E
    F -- passes --> G[You review<br/>edit · regenerate · approve]
    G -- regenerate --> E
    G -- approve --> H[Publish<br/>YouTube]
```

1. **Preflight**: `ffprobe` and Pillow validate the media against every selected platform's specs.
2. **Ingestion**: video audio is transcribed (or images are analysed with vision) into a *Content Brief*: thesis, key points, hooks, keywords, chapters.
3. **Research**: the AI plans 2–3 search queries, fetches results and any competitor links, and distills them into a packaging playbook. Reused from cache when possible.
4. **Strategy**: for each platform, a writer drafts copy and a critic grades it. Code-level checks reject anything that breaks hard rules; up to 2 automatic rewrites.
5. **Approval**: the graph *interrupts* and waits for you. State is checkpointed in Postgres.
6. **Publish**: approved copy and media go out through the platform API.

## Tech stack

**Backend:** Python 3.11+, FastAPI, LangGraph (+ `langgraph-checkpoint-postgres`), SQLAlchemy 2, PostgreSQL, Groq (Whisper + LLM), any OpenAI-compatible LLM as primary, Tavily / Wigolo, Google YouTube Data API, Cloudflare R2 (S3 API), FFmpeg, `uv`

**Frontend:** React 19, TypeScript, Vite 6, Tailwind CSS v4, Zustand, lucide-react, Vitest + Testing Library

---

## Getting started

### Prerequisites

| Tool | Why | Get it |
|---|---|---|
| Python **3.11+** and [`uv`](https://docs.astral.sh/uv/) | Backend | `pip install uv` or see uv docs |
| Node.js **20+** | Frontend | [nodejs.org](https://nodejs.org) |
| **FFmpeg** (`ffmpeg` + `ffprobe` on PATH) | Media preflight & audio extraction | [ffmpeg.org](https://ffmpeg.org/download.html) |
| **PostgreSQL** database | Jobs, settings & pipeline checkpoints | [Neon](https://neon.tech) free tier works great, or any local Postgres |
| **Groq API key** | Transcription + LLM (free tier available) | [console.groq.com](https://console.groq.com) |

Optional: an OpenAI-compatible primary LLM key (Agnes by default; Groq is used automatically if it's missing), a [Tavily](https://tavily.com) key or local [Wigolo](https://www.npmjs.com/package/wigolo) for web research, and Google OAuth credentials for YouTube publishing.

### 1. Clone

```bash
git clone https://github.com/ammarahmad-io/Social-Studio.git
cd Social-Studio
```

### 2. Backend

```bash
cd backend
cp .env.example .env
```

Fill in `backend/.env`. At minimum:

```env
DATABASE_URL="postgresql+psycopg://USER:PASSWORD@HOST/DBNAME?sslmode=require"
ENCRYPTION_KEY=        # generate below
GROQ_API_KEY=
```

Generate the encryption key (used to encrypt saved API keys and OAuth tokens):

```bash
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

> ⚠️ Keep `ENCRYPTION_KEY` safe and stable. If you lose or change it, saved keys and connected accounts can't be decrypted and must be re-entered.

Install and run (tables are created automatically on first start):

```bash
uv sync
uv run uvicorn app.main:app --reload
```

The API runs at `http://127.0.0.1:8000`. Check `http://127.0.0.1:8000/health`, or explore the interactive docs at `/docs`.

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. The frontend talks to `http://127.0.0.1:8000` by default; override with `VITE_API_BASE_URL` if needed.

### 4. Web research (optional, recommended)

Pick one in the app under **Settings → Web Search**:

- **Wigolo (free, local):** run `npx wigolo serve` (listens on `http://127.0.0.1:3333`).
- **Tavily (cloud):** paste your API key in Settings. It's stored encrypted.
- **Off:** skip research; the AI uses general best practices only.

With auto-fallback on, if Wigolo isn't running, Social Studio switches to Tavily automatically.

### 5. YouTube publishing (optional)

1. In [Google Cloud Console](https://console.cloud.google.com), create a project and enable **YouTube Data API v3**.
2. Configure the **OAuth consent screen** (External) and add your Google account as a **test user**.
3. Create an **OAuth client ID** → *Web application*, with redirect URI `http://localhost:8000/api/oauth/youtube/callback`.
4. Put the credentials in `backend/.env`:
   ```env
   GOOGLE_CLIENT_ID=
   GOOGLE_CLIENT_SECRET=
   ```
5. Restart the backend, then go to **Settings → Accounts → Connect YouTube**.

> Note: Google restricts videos uploaded through unaudited API projects to **private**. For public uploads, your project needs to pass YouTube's API audit.

---

## Using Social Studio

1. **Composer**: pick a post type (short video, long video, or image carousel) and the platforms you want.
2. **Upload** your media. Preflight shows instantly whether it fits each platform.
3. **Guide the AI** *(optional)*: add notes (topic, tone, promo codes, real links you want included), choose the language, and paste up to 3 competitor post links.
4. **Start AI Analysis**: watch each stage run live in the pipeline panel.
5. **Approval Studio**: review each platform's copy with a live preview.
   - **Quick Stats** shows the score, a per-category breakdown, and the critic's notes.
   - **Competitor links** shows which links the AI actually read.
   - Edit anything directly, or type feedback (e.g. *"shorter title, keyword first, no chapters"*) and hit **Regenerate**.
6. **Approve → Publish**: choose visibility and publish. Every job stays in **Recent Jobs**, so you can reopen, finish later, or delete it.

> 💡 **Tip:** The AI never invents links. Put any URLs you want in the description into *Notes for the AI*.

---

## Configuration reference

All settings live in `backend/.env` (see [`backend/.env.example`](backend/.env.example) for the full list).

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | ✅ | PostgreSQL URL (`postgresql+psycopg://…`) |
| `ENCRYPTION_KEY` | ✅ | Fernet key for encrypting stored secrets |
| `GROQ_API_KEY` | ✅ | Whisper transcription + LLM fallback |
| `AGNES_API_KEY` / `AGNES_BASE_URL` / `AGNES_MODEL` | | Primary OpenAI-compatible LLM; falls back to Groq when unset |
| `TAVILY_API_KEY` | | Cloud web search (can also be set in the UI) |
| `WIGOLO_BASE_URL` | | Local search server, default `http://127.0.0.1:3333` |
| `DEFAULT_STORAGE_MODE` | | `local` (default) or `r2` |
| `R2_*` | | Cloudflare R2 credentials (can also be set in the UI) |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | | YouTube OAuth |
| `CORS_ORIGINS` | | Allowed frontend origins |
| `PLAYBOOK_CACHE_TTL_DAYS` | | Research cache lifetime (default 7) |
| `RESEARCH_MAX_REFERENCE_URLS` | | Max competitor links read per run (default 3) |
| `LANGSMITH_*` | | Optional LangSmith tracing |

## Project structure

```
Social-Studio/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers: uploads, pipeline (SSE), publish, oauth, settings
│   │   ├── graphs/         # LangGraph: parent pipeline, ingestion, research, strategy (writer + critic)
│   │   ├── services/       # LLM clients, transcriber, preflight, search providers, storage, publishers
│   │   ├── specs/          # Platform rules (registry.py) + per-platform output schemas
│   │   └── db/             # SQLAlchemy models & session
│   └── tests/              # pytest suite (mocked, no network needed)
├── frontend/
│   └── src/
│       ├── pages/          # Publish, Jobs, Accounts, Storage, Web Search
│       ├── components/     # Composer, Approval Studio, pipeline runner, UI kit
│       ├── store/          # Zustand app state
│       └── lib/            # Routing, platform limits, helpers
├── docs/                   # Demo video & screenshots
└── .github/workflows/ci.yml
```

## Running tests

```bash
# Backend (mocked LLM/network; no API keys needed)
cd backend && uv run pytest

# Frontend
cd frontend && npm test
```

CI runs both suites on every push and pull request to `main`.

## Security notes

- **Social Studio is a single-user, self-hosted tool with no login.** Anyone who can reach the backend can use your connected accounts and API keys. Run it on `localhost` (the default) and **don't expose port 8000 to the internet** without adding authentication in front of it.
- API keys entered in the UI, R2 credentials and OAuth tokens are **encrypted at rest** (Fernet) and are never returned by the API (only masked hints).
- `.env` is git-ignored. Never commit real credentials.
- Found a vulnerability? Please open a private security advisory on GitHub rather than a public issue.

## Roadmap

- [ ] Publishing to Instagram, Facebook Pages and LinkedIn
- [ ] Scheduled posting
- [ ] Thumbnail suggestions
- [ ] Post-publish analytics feedback loop
- [ ] Docker Compose one-command setup

## Contributing

Contributions are welcome!

1. Fork the repo and create a branch: `git checkout -b feat/my-feature`
2. Make your change **with tests** (`uv run pytest` and `npm test` should pass).
3. Open a pull request describing what changed and why.

Adding a new platform? Start with its rules in `backend/app/specs/registry.py` and its output schema in `backend/app/specs/outputs.py`. The writer, critic and frontend limits are driven by those specs.

## License

[MIT](LICENSE) © 2026 Ammar Ahmad
