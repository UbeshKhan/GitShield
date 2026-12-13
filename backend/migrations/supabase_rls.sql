-- Supabase Row Level Security for GitShield.
-- Run once in the Supabase SQL editor after the backend migrations created the
-- tables. The backend connects as the owner and bypasses RLS; these policies
-- protect the tables if the anon/authenticated key ever reaches them directly.
--
-- Rows with user_id IS NULL (pre-auth legacy data) are invisible to users.

alter table public.profiles enable row level security;
alter table public.user_settings enable row level security;
alter table public.analysis_runs enable row level security;
alter table public.reports enable row level security;

-- Profiles: a user reads and updates only their own profile. The backend
-- inserts profiles through the owner connection.
drop policy if exists profiles_select_own on public.profiles;
create policy profiles_select_own on public.profiles
  for select to authenticated
  using (id = auth.uid()::text);

drop policy if exists profiles_update_own on public.profiles;
create policy profiles_update_own on public.profiles
  for update to authenticated
  using (id = auth.uid()::text)
  with check (id = auth.uid()::text);

-- Per-user settings.
drop policy if exists user_settings_own on public.user_settings;
create policy user_settings_own on public.user_settings
  for all to authenticated
  using (user_id = auth.uid()::text)
  with check (user_id = auth.uid()::text);

-- Scans.
drop policy if exists analysis_runs_own on public.analysis_runs;
create policy analysis_runs_own on public.analysis_runs
  for all to authenticated
  using (user_id = auth.uid()::text)
  with check (user_id = auth.uid()::text);

-- Reports and their findings (findings are stored inside report_json).
drop policy if exists reports_own on public.reports;
create policy reports_own on public.reports
  for all to authenticated
  using (user_id = auth.uid()::text)
  with check (user_id = auth.uid()::text);

-- runtime_settings is global configuration: no authenticated policies.
alter table public.runtime_settings enable row level security;

-- LogGuard incidents: a user sees their own incidents plus shared system rows
-- (owner_id IS NULL). Writes come from the backend only.
alter table public.incidents enable row level security;
drop policy if exists incidents_read_own on public.incidents;
create policy incidents_read_own on public.incidents
  for select to authenticated
  using (owner_id = auth.uid()::text or owner_id is null);
alter table public.incidents force row level security;
