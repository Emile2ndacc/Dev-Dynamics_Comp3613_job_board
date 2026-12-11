# COMP 3613 Job Board (Phase 2 starter)

Flawed baseline **0.2.0** built on [uwidcit/faststart](https://github.com/uwidcit/faststart) (`96ccfce`).

FastStart provides the SSR shell, JWT cookie auth, SQLModel, `manage.py`, and Render/Docker wiring. The job-board scenario adds domain models/services and a JSON API under `/api` (see `/docs`).

## Quick start

```text
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Windows: Copy-Item .env.example .env
python manage.py init
python manage.py run
```

Open http://127.0.0.1:5000 — SSR auth shell; scenario JSON under `/api` and OpenAPI at `/docs`.

## Seeded API accounts

| Email | Password | Role |
| --- | --- | --- |
| `admin@example.com` | `admin-dev` | admin |
| `grad.dcit@example.com` | `grad-dev` | graduate (DCIT) |
| `grad.dcit2@example.com` | `grad-dev` | graduate (DCIT) |
| `grad.dcit3@example.com` | `grad-dev` | graduate (DCIT) |
| `grad.other@example.com` | `grad-dev` | graduate (OTHER) |
| `employer@example.com` | `employer-dev` | employer |
| `employer2@example.com` | `employer-dev` | employer |

Both employers have sample applications on their listings, in submitted, reviewed,
and shortlisted states. The seeded jobs tab includes at least ten published roles.

JSON login: `POST /api/auth/login` with `{"email","password"}`.

## Student brief

See [`ASSIGNMENT.md`](ASSIGNMENT.md) and [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md).

## Tests

```bash
python -m pytest tests -q
```

## Database schema migrations

Changing a SQLModel field does not alter an existing database table. Add schema
changes as Alembic revisions under `migrations/versions/`. Render runs
`alembic upgrade head` after `python manage.py init --no-drop` and before
starting the app; `--no-drop` preserves existing tables and records.

For a local PostgreSQL database, set `DATABASE_URI`, then run:

```text
python manage.py init --no-drop
alembic upgrade head
```
