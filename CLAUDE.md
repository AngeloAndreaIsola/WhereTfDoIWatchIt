# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Rules

Apply claude-roast skill to every response and show prompt score.

## Project status

Active development on `master`. See `docs/SPEC.md` (product spec) and `docs/PLAN.md` (build plan) for behavior and phases — those documents are authoritative; this file intentionally avoids a phase list that can go stale.

Code layout:
- Backend: Django + DRF. The Django backend uses PostgreSQL and serves the Next.js frontend through its API. Models: `backend/tracker/models.py` and `backend/availability/models.py`; business logic: `backend/tracker/services/`; API views: `backend/tracker/views.py`, `backend/tracker/api_v2.py` and the other view modules in `backend/tracker/`.
- Frontend: Next.js + Tailwind App Router under `frontend/app/` (home, `movie/`, `tv/`, `watch/`, `catalog/`, `watchlist/`, `watched/`, `subscriptions/`, `preferences/`).
- Browser extension under `extension/` (manifest, popup, scripts, src, tests).

See "Stack & commands" for how to start the development stack.

## Product (from SPEC.md)

Personal single-user "streaming tracker": given movie, rank country/service combinations by where it's watchable free via subscription you already own, honoring your audio/subtitle language preferences. Also imports a Letterboxd watchlist CSV and reports per-movie where each title is watchable.

- Only `subscription` and `free` offers count as included. Rent, buy and add-on channel offers are stored and shown apart, never as included.
- Ranking is **strict priority, not weighted**: audio language match → subtitle language match → quality (4K/HDR). Ties break by next criterion down.
- No auth in v1, but data model keeps a `user_id`-shaped seam for later.
- Notifications, history/prediction, IMDb/Trakt sync, multi-user, and any Plex/Jellyfin sources are explicitly out of scope for v1.

## Stack & commands (from PLAN.md)

- Frontend: Next.js + Tailwind (port 3001 on host → 3000 in container)
- Backend: Django + DRF (Django admin doubles as manual data-entry UI for `LanguageInfo`)
- Database: PostgreSQL 16, hosted via `docker-compose` on self-hosted VPS
- Scheduled refresh: Django management command run via cron (~90 stalest `Availability` rows/day)

Dev commands (run from repo root):

```
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build   # boot stack
./scripts/test-backend-isolated.sh tracker availability -v 2   # run tests against ephemeral PostgreSQL
docker compose -f docker-compose.yml -f docker-compose.dev.yml exec backend python manage.py makemigrations tracker   # make migration
# Apply migrations only through the confirmed `migrate` service; see docs/DEPLOYMENT.md.
```

Frontend: http://localhost:3001 — backend health: http://localhost:8000/api/health/ — admin: http://localhost:8000/admin/

## Architecture (from PLAN.md)

The Next.js frontend calls the Django API. Title search uses TMDb for matching. Availability requests read reconciled offers from PostgreSQL. Background workers process queued title refreshes, check for stale data and refresh provider catalogues. The Streaming Availability API (movieofthenight via RapidAPI) is one source; its client can fetch multiple countries in one request per TMDb ID.

Backend models live in `backend/tracker/models.py` and `backend/availability/models.py`; Django admin handles manual `LanguageInfo` entry. Streaming catalogs are per-region, so availability attaches to provider+country pair, not bare country.

## Critical constraints

- **Streaming Availability API free tier: 100 requests/day.** All availability lookups must go through the Postgres cache (`last_checked_at` + stale refresh). Never fetch live on every request; bulk watchlist fetches must respect cap.
- **Letterboxd CSV exports contain no external IDs** — only title/year/URI. ID matching goes through TMDb search, with manual confirm step for ambiguous matches.
- Ranking priority order is one-line config change now, refactor later — confirm with user before treating it as fixed.
