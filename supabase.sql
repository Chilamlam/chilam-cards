-- chilam-cards 表结构：在 Supabase Dashboard → SQL Editor 里粘贴运行一次即可。
-- 应用用 service_role key 访问（绕过 RLS），不需要建 policy。
-- 如果以后想用 anon key + RLS，再按 users 表的模式补 policy。

create table if not exists public.cards (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    issuer text default '',
    kind text not null default '信用卡',
    region text default '',
    currency text,
    annual_fee_date date,
    notes text,
    created_at timestamptz not null default now()
  );

create table if not exists public.card_perks (
    id uuid primary key default gen_random_uuid(),
    card_id uuid not null references public.cards (id) on delete cascade,
    title text not null,
    detail text,
    expires_at date,
    created_at timestamptz not null default now()
  );

create index if not exists card_perks_card_id_idx on public.card_perks (card_id);
create index if not exists card_perks_expires_at_idx on public.card_perks (expires_at);
