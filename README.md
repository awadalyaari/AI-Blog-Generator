# AI Blog Generator

Turn YouTube videos into blog articles with AI. A Django app that downloads a video's
audio track, transcribes it with **AssemblyAI**, and writes a readable article with the
**OpenAI** API. Every generated article is saved per-user and can be browsed later.

> Originally built as a learning project (YouTube → pytube → AssemblyAI → OpenAI);
> now refactored with environment-driven configuration, completed persistence features,
> a test suite, and CI.

## Features

- 🔐 User accounts (signup / login / logout) with Django's password validation
- 📝 One-click blog generation from a YouTube link (audio download → transcription → LLM)
- 💾 Generated articles are saved to the database — **My Blogs** list + article detail pages
- 🛡️ CSRF-protected endpoints, POST-only logout, per-user data isolation, input validation
- 🧹 Temporary audio files are cleaned up after every run
- ✅ Test suite (21 tests) and GitHub Actions CI

## How it works

```
YouTube link → yt-dlp (download audio) → AssemblyAI (transcribe) → OpenAI (write article)
                                                                    ↓
                                                      saved to DB → My Blogs page
```

The pipeline lives in `ai_blog_app/blog_generator/services.py`; the HTTP layer in
`views.py`. Failures at any step surface as friendly JSON errors — missing API keys,
invalid links, transcription or generation failures are all handled.

## Tech stack

- Python 3.11+ / Django 5.2
- SQLite by default; PostgreSQL via `DATABASE_URL` (e.g. Neon, Supabase) using `dj-database-url`
- `yt-dlp` for audio download (replaces the unmaintained `pytube`)
- `assemblyai` for transcription, `openai` (Chat Completions API) for article generation
- Tailwind CSS (bundled locally in `static/css/`)

## Getting started

### 1. Prerequisites

- Python 3.11+
- An [OpenAI](https://platform.openai.com/) API key
- An [AssemblyAI](https://www.assemblyai.com/) API key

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

| Variable                | Required | Default                        | Purpose                                        |
| ----------------------- | -------- | ------------------------------ | ---------------------------------------------- |
| `DJANGO_SECRET_KEY`     | prod     | insecure dev key               | Django secret key                              |
| `DJANGO_DEBUG`          | no       | `True`                         | Set `False` in production                      |
| `DJANGO_ALLOWED_HOSTS`  | prod     | `*` while `DEBUG=True`         | Comma-separated host list when `DEBUG=False`   |
| `DATABASE_URL`          | no       | local SQLite file              | Any Django database URL (e.g. Postgres)        |
| `OPENAI_API_KEY`        | yes      | —                              | OpenAI API key                                 |
| `OPENAI_MODEL`          | no       | `gpt-4o-mini`                  | Model used for article generation              |
| `ASSEMBLYAI_API_KEY`    | yes      | —                              | AssemblyAI API key                             |

### 4. Run

```bash
cd ai_blog_app
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000, sign up, paste a YouTube link, and generate your first article.

The Django admin is available at `/admin/` (`python manage.py createsuperuser`).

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
│   ├── models.py           # Blog model (user FK, title, link, content)
│   ├── services.py         # yt-dlp / AssemblyAI / OpenAI integrations
│   ├── views.py            # pages, auth, JSON generation endpoint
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
- The generation endpoint requires login, sends errors as JSON, and validates that the
  submitted link is a real http(s) URL before touching external services.
- Articles are only visible to the user who generated them.

## Roadmap ideas

- Background job queue so long videos don't block the request (Celery / Django-Q)
- Render markdown instead of plain text
- Use YouTube captions when available (free + faster than paid transcription)
- Password reset emails, pagination for My Blogs
