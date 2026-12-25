drop table if exists layout_layers;

create table if not exists layout_layers (
  id uuid primary key default gen_random_uuid(),
  project_phase text not null,
  layer_name text not null check (layer_name in ('plots', 'roads', 'roads_surface', 'compound_wall')),
  storage_bucket text not null,
  storage_path text not null,
  public_url text not null,
  version text not null default '1',
  feature_count integer not null default 0,
  updated_at timestamptz not null default now(),
  unique(project_phase, layer_name)
);

create index if not exists idx_layout_layers_phase on layout_layers(project_phase);
