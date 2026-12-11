create extension if not exists pgcrypto;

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
  created_by uuid,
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
