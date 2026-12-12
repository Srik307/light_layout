create extension if not exists pgcrypto;

create table if not exists agents (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  username text not null unique,
  password_hash text not null,
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

create index if not exists idx_agents_username on agents(username);

create table if not exists clients (
  id uuid primary key default gen_random_uuid(),
  agent_id uuid not null references agents(id) on delete cascade,
  project_phase text not null,
  internal_name text not null,
  display_name text not null,
  encrypted_token text not null unique,
  share_url text not null,
  is_link_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(agent_id, internal_name)
);

create index if not exists idx_clients_agent on clients(agent_id);
create index if not exists idx_clients_phase on clients(project_phase);
create unique index if not exists uq_client_encrypted_token on clients(encrypted_token);

create table if not exists client_wishlists (
  id uuid primary key default gen_random_uuid(),
  client_id uuid not null references clients(id) on delete cascade,
  project_phase text not null,
  plot_no text not null,
  added_by text not null default 'client',
  created_at timestamptz not null default now(),
  unique(client_id, project_phase, plot_no)
);

create index if not exists idx_wishlists_client on client_wishlists(client_id);
create index if not exists idx_wishlists_phase on client_wishlists(project_phase);
create index if not exists idx_wishlists_plot on client_wishlists(plot_no);

create table if not exists project_sheets (
  id uuid primary key default gen_random_uuid(),
  project_phase text not null,
  sheet_label text not null,
  start_plot text not null default '',
  end_plot text not null default '',
  sheet_url text not null,
  spreadsheet_id text not null,
  gid text not null default '0',
  as_on_label text,
  reported_vacant_count integer,
  last_synced_at timestamptz,
  sync_status text not null default 'syncing' check (sync_status in ('synced','syncing','error')),
  error_message text,
  created_by uuid references agents(id) on delete set null,
  created_at timestamptz not null default now()
);

create index if not exists idx_project_sheets_phase on project_sheets(project_phase);

create table if not exists plot_inventory (
  id uuid primary key default gen_random_uuid(),
  project_phase text not null,
  plot_no text not null,
  sqft numeric,
  facing text,
  status text not null default 'Available' check (status in ('Available','Booked','Registered')),
  source_sheet_id uuid not null references project_sheets(id) on delete cascade,
  updated_at timestamptz not null default now(),
  unique(project_phase, plot_no)
);

create index if not exists idx_plot_inventory_phase on plot_inventory(project_phase);
create index if not exists idx_plot_inventory_plot on plot_inventory(plot_no);
