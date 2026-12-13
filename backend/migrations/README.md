# Database migrations

The core GitShield schema is versioned in `app/storage/database.py` and applied
automatically at startup. Each version is recorded in `schema_migrations`.

| Version | Purpose |
|---|---|
| `001_core_schema` | Runs, reports, runtime settings, per-user settings. SQLite also keeps the retired `users`/`sessions` tables so old data is not lost. |
| `002_user_ownership` | Adds `user_id` to existing `analysis_runs` / `reports` databases and creates the ownership indexes. Existing rows stay `NULL`. |
| `003_profiles` | Creates `profiles`, keyed by the Supabase user id (`sub`). Old `users` rows are **not** copied. |

## Local SQLite

Set `GITSHIELD_DATABASE_PATH` (default `data/gitshield.db`). No manual step is
needed: opening the database applies any missing version.

## Supabase PostgreSQL

Set `DATABASE_URL` to the project connection string (use the pooler URL for
serverless deployments). On first start the same migrations create the tables.

`supabase_rls.sql` is **not** applied automatically. Run it once in the
Supabase SQL editor (or with `psql`) after the tables exist:

```bash
psql "$DATABASE_URL" -f backend/migrations/supabase_rls.sql
```

It enables Row Level Security and adds `auth.uid()` policies. The backend
connects as the database owner, which bypasses RLS, so the API ownership checks
remain mandatory.

## Legacy data

Rows created before authentication have `user_id = NULL`. They remain in place
and are invisible to every user. There is deliberately no automatic backfill:
assigning old scans to a new Supabase account would be a guess. If a real
mapping is needed, write it explicitly and test it on a database copy first.
