-- Strengthen commands RLS and support per-user Instinct controllers

-- 1. Add agent_type and last_seen_at to public.controllers
alter table public.controllers
  add column if not exists agent_type text not null default 'instinct'
    check (agent_type in ('instinct', 'web', 'cli')),
  add column if not exists last_seen_at timestamptz;

-- 2. Add session_id, controller_id, sig, and sig_ts to public.commands
alter table public.commands
  add column if not exists session_id uuid references public.sessions(id) on delete cascade,
  add column if not exists controller_id uuid references public.controllers(id) on delete set null,
  add column if not exists sig text,
  add column if not exists sig_ts bigint;

grant insert (session_id, controller_id, sig, sig_ts) on public.commands to authenticated;

-- 3. Update commands_insert_active RLS policy
drop policy if exists "commands_insert_active" on public.commands;

create policy "commands_insert_active"
on public.commands
for insert
to authenticated
with check (
  user_id = auth.uid()
  and sig is not null
  and length(trim(sig)) > 0
  and sig_ts is not null
  and exists (
    select 1
    from public.sessions s
    where s.id = session_id
      and s.user_id = auth.uid()
      and s.status = 'active'
      and s.expires_at > now()
  )
  and exists (
    select 1
    from public.controllers c
    where c.id = controller_id
      and c.user_id = auth.uid()
  )
);
