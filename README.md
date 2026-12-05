# AI Blog Generator

Turn YouTube videos into blog articles with AI. A Django app that grabs a video's
captions (or downloads the audio and transcribes it with **AssemblyAI**), then writes a
readable Markdown article with the **OpenAI** API. Generation runs as a background job,
and every article is saved per-user and browsable later.

> Originally built as a learning project (YouTube → pytube → AssemblyAI → OpenAI);
> now refactored with environment-driven configuration, completed persistence features,
> a test suite, and CI.

## Features

- 🔐 User accounts (signup / login / logout) with Django's password validation
- 📝 One-click blog generation from a YouTube link
- ⚡ **Non-blocking:** requests return instantly; a background job runs the pipeline
  while the page polls for the result (set `GENERATION_ASYNC=False` for synchronous mode)
- 💰 **Captions first:** existing YouTube captions are used when available (free and
  instant); only videos without captions fall back to audio download + paid transcription
- 💾 Generated articles are saved to the database — paginated **My Blogs** list + article
  detail pages
- 🖋️ Articles render as Markdown, HTML-escaped first so generated content can never
  inject scripts
- 🛡️ CSRF-protected endpoints, POST-only logout, per-user data isolation, input validation
- 🧹 Temporary audio files are cleaned up after every run
- ✅ Test suite (30+ tests) and GitHub Actions CI

## How it works

```
YouTube link → POST /generate-blog/ → GenerationJob created → 202 {job_id}
                                            │ (background thread)
                    captions available? ──yes──▶ YouTube captions (free)
                            │no                        │
                            ▼                          ▼
                yt-dlp download audio ──▶ AssemblyAI        │
                            │                              │
                            └──────────┬───────────────────┘
                                       ▼
                          OpenAI (Chat Completions) → Markdown article
                                       ▼
                        Blog saved → frontend polls GET /generate-blog/<id>/status/
```

The pipeline lives in `ai_blog_app/blog_generator/services.py`, the job worker in
`jobs.py`, and the HTTP layer in `views.py`. Failures at any step surface as friendly
JSON errors — missing API keys, invalid links, transcription or generation failures are
all handled.

## Tech stack

- Python 3.11+ / Django 5.2
- SQLite by default; PostgreSQL via `DATABASE_URL` (e.g. Neon, Supabase) using `dj-database-url`
- `youtube-transcript-api` for captions, `yt-dlp` for audio download (replaces `pytube`)
- `assemblyai` for transcription, `openai` (Chat Completions API) for article generation
- `markdown` for rendering articles as HTML (input escaped first)
- Tailwind CSS (bundled locally in `static/css/`)

## Getting started

### 1. Prerequisites

- Python 3.11+
- An [OpenAI](https://platform.openai.com/) API key
- An [AssemblyAI](https://www.assemblyai.com/) API key (only used for videos without captions)

### 2. Install

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configure environment

```bash
cp ai_blog_app/.env.example ai_blog_app/.env
# then edit ai_blog_app/.env and set your keys
```

| Variable                | Required | Default          | Purpose                                      |
| ----------------------- | -------- | ---------------- | -------------------------------------------- |
| `DJANGO_SECRET_KEY`     | prod     | insecure dev key | Django secret key                            |
| `DJANGO_DEBUG`          | no       | `True`           | Set `False` in production                    |
| `DJANGO_ALLOWED_HOSTS`  | prod     | `*` while `DEBUG=True` | Comma-separated hosts when `DEBUG=False` |
| `DATABASE_URL`          | no       | local SQLite     | Any Django database URL (e.g. Postgres)      |
| `OPENAI_API_KEY`        | yes      | —                | OpenAI API key                               |
| `OPENAI_MODEL`          | no       | `gpt-4o-mini`    | Model used for article generation            |
| `ASSEMBLYAI_API_KEY`    | fallback | —                | Used when a video has no captions            |
| `GENERATION_ASYNC`      | no       | `True`           | `False` = run pipeline inside the request    |
| `BLOGS_PER_PAGE`        | no       | `6`              | Articles per page on My Blogs                |

### 4. Run

```bash
cd ai_blog_app
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000, sign up, paste a YouTube link, and generate your first article.
The POST returns immediately; the page polls the job status until the article appears.

The Django admin is available at `/admin/` (`python manage.py createsuperuser`) —
blogs and generation jobs (with statuses and errors) are both visible there.

## Testing & linting

```bash
pip install -r requirements-dev.txt
cd ai_blog_app
python manage.py test
ruff check .
```

CI (`.github/workflows/ci.yml`) runs linting, Django system checks, and the test suite
on every push and pull request — using SQLite, so no secrets are needed in CI.

## Project structure

```
ai_blog_app/
├── ai_blog_app/            # Django project (settings, urls, wsgi/asgi)
├── blog_generator/
│   ├── models.py           # Blog + GenerationJob models
│   ├── services.py         # captions / yt-dlp / AssemblyAI / OpenAI integrations
│   ├── jobs.py             # background worker (thread-based; swap for Celery if needed)
│   ├── rendering.py        # safe Markdown → HTML rendering
│   ├── views.py            # pages, auth, generation + status endpoints
│   ├── templates/          # base + index/login/signup/blog list/detail
│   └── tests.py
├── static/css/             # Tailwind CSS
├── manage.py
├── .env.example            # copy to .env and fill in real values
requirements.txt            # pinned runtime dependencies
```

## Security notes

- **No secrets live in the code.** All credentials come from environment variables
  (`.env`, which is gitignored). If a secret was ever committed, rotate it — removing it
  from the code alone does not remove it from git history.
- Article content is HTML-escaped before Markdown rendering, so transcript/LLM output
  can never inject scripts.
- The generation endpoints require login and validate that the submitted link is a real
  http(s) URL before touching external services; job status is only visible to its owner.
- Articles are only visible to the user who generated them.

## Roadmap ideas

- Swap the thread-based worker for Celery/Django-Q + Redis when scaling up
- Password reset emails
- Progress events via WebSockets/SSE instead of polling
- Deployment guide (Docker, gunicorn/whitenoise)
