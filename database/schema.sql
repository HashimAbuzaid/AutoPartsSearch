-- =====================================================================
-- Auto Parts Spec Search — Supabase (Postgres) Schema
-- Run this in Supabase SQL Editor, or via `supabase db push` / migrations.
-- =====================================================================

-- Extensions needed for fuzzy search / trigram matching on part numbers
create extension if not exists pg_trgm;
create extension if not exists "uuid-ossp";

-- ---------------------------------------------------------------------
-- 1. pdf_uploads
--    One row per uploaded PDF file. Tracks the raw file + processing state.
--    The actual PDF binary lives in Supabase Storage (bucket: "part-pdfs"),
--    this table just stores the storage path/metadata.
-- ---------------------------------------------------------------------
create type upload_status as enum (
  'uploaded',       -- file saved, not yet processed
  'processing',     -- extraction job running
  'needs_review',   -- extracted but low confidence / OCR fallback used
  'approved',       -- admin confirmed, part record is live
  'failed',         -- extraction failed completely
  'duplicate'        -- matched an existing part_number, skipped/merged
);

create table pdf_uploads (
  id                uuid primary key default uuid_generate_v4(),
  original_filename text not null,
  storage_path      text not null,              -- path inside Supabase Storage bucket
  file_hash         text not null,               -- sha256 of file bytes, used for duplicate detection
  file_size_bytes   bigint,
  status            upload_status not null default 'uploaded',
  used_ocr          boolean not null default false,
  extraction_confidence numeric(4,3),            -- 0.000 - 1.000
  error_message     text,
  uploaded_by       uuid references auth.users(id),
  uploaded_at       timestamptz not null default now(),
  processed_at      timestamptz,
  reviewed_by       uuid references auth.users(id),
  reviewed_at       timestamptz
);

create unique index idx_pdf_uploads_file_hash on pdf_uploads(file_hash);
create index idx_pdf_uploads_status on pdf_uploads(status);

-- ---------------------------------------------------------------------
-- 2. parts
--    One row per unique part number. This is the core searchable table.
-- ---------------------------------------------------------------------
create table parts (
  id                    uuid primary key default uuid_generate_v4(),
  upload_id             uuid references pdf_uploads(id) on delete set null,

  part_number           text not null,          -- e.g. "13-3818"
  cardone               text,                    -- CARDONE field (sometimes same as part_number, sometimes a cross-ref)
  oe_manufacturer       text,
  bleeder_side          text,
  casting_number        text,
  casting_material      text,
  bracket_casting_number text,
  bbb_nugeon            text,
  piston_dia            text,
  piston_material       text,
  inlet                 text,
  bleeder                text,
  notes                 text,

  raw_extracted_text    text,                    -- full raw text dump, kept for debugging/re-parsing
  extraction_confidence numeric(4,3),
  needs_review          boolean not null default false,

  pdf_storage_path      text not null,           -- copy of the source-of-truth PDF location
  created_at            timestamptz not null default now(),
  updated_at            timestamptz not null default now()
);

-- Part numbers should be unique (this is what "duplicate handling" checks against)
create unique index idx_parts_part_number on parts (upper(part_number));
create index idx_parts_part_number_trgm on parts using gin (part_number gin_trgm_ops);
create index idx_parts_cardone_trgm on parts using gin (cardone gin_trgm_ops);

-- ---------------------------------------------------------------------
-- 3. vehicle_applications
--    One row per "Make Model YearStart YearEnd" line under a part's
--    Application section. A part can have many application rows.
-- ---------------------------------------------------------------------
create table vehicle_applications (
  id            uuid primary key default uuid_generate_v4(),
  part_id       uuid not null references parts(id) on delete cascade,

  make          text not null,
  model         text not null,
  year_start    integer not null,
  year_end      integer not null,
  raw_line      text not null,       -- original text, e.g. "Honda CR-V 2007 2011"

  created_at    timestamptz not null default now()
);

create index idx_vehicle_app_part_id on vehicle_applications(part_id);
create index idx_vehicle_app_make on vehicle_applications(lower(make));
create index idx_vehicle_app_model on vehicle_applications(lower(model));
create index idx_vehicle_app_years on vehicle_applications(year_start, year_end);
-- Composite index for the common "Year + Make + Model" search
create index idx_vehicle_app_search on vehicle_applications(lower(make), lower(model), year_start, year_end);

-- ---------------------------------------------------------------------
-- 4. part_images
--    Images extracted from each PDF (product photos, diagrams).
-- ---------------------------------------------------------------------
create table part_images (
  id            uuid primary key default uuid_generate_v4(),
  part_id       uuid not null references parts(id) on delete cascade,
  storage_path  text not null,      -- Supabase Storage path, bucket: "part-images"
  page_number   integer,
  ordinal       integer not null default 0,   -- display order
  created_at    timestamptz not null default now()
);

create index idx_part_images_part_id on part_images(part_id);

-- ---------------------------------------------------------------------
-- 5. extraction_field_log
--    Optional but recommended: logs which raw text line matched which
--    field during parsing, and the parser's confidence per field. Makes
--    the admin review UI much easier to build (highlight low-confidence
--    fields) and helps you debug/tune the parser over time.
-- ---------------------------------------------------------------------
create table extraction_field_log (
  id            uuid primary key default uuid_generate_v4(),
  part_id       uuid not null references parts(id) on delete cascade,
  field_name    text not null,
  raw_match     text,
  confidence    numeric(4,3),
  created_at    timestamptz not null default now()
);

create index idx_field_log_part_id on extraction_field_log(part_id);

-- ---------------------------------------------------------------------
-- updated_at trigger for parts
-- ---------------------------------------------------------------------
create or replace function set_updated_at()
returns trigger as $$
begin
  new.updated_at = now();
  return new;
end;
$$ language plpgsql;

create trigger trg_parts_updated_at
before update on parts
for each row execute function set_updated_at();

-- ---------------------------------------------------------------------
-- 6. Row Level Security (RLS)
--    Public (anon) users: read-only access to approved parts + their
--    applications/images. Admin writes go through the service role key
--    from the FastAPI backend (which bypasses RLS), so no INSERT/UPDATE
--    policy is needed for anon/authenticated roles.
-- ---------------------------------------------------------------------
alter table parts enable row level security;
alter table vehicle_applications enable row level security;
alter table part_images enable row level security;
alter table pdf_uploads enable row level security;
alter table extraction_field_log enable row level security;

create policy "Public can read parts"
  on parts for select
  using (true);

create policy "Public can read vehicle applications"
  on vehicle_applications for select
  using (true);

create policy "Public can read part images"
  on part_images for select
  using (true);

-- pdf_uploads and extraction_field_log are admin-only; no public policy,
-- so they're inaccessible to anon/authenticated roles and only reachable
-- via the backend's service-role key.

-- ---------------------------------------------------------------------
-- 7. Convenience view for search results (part + aggregated vehicle list)
-- ---------------------------------------------------------------------
create or replace view parts_search_view as
select
  p.id,
  p.part_number,
  p.cardone,
  p.oe_manufacturer,
  p.bleeder_side,
  p.casting_number,
  p.casting_material,
  p.bracket_casting_number,
  p.bbb_nugeon,
  p.piston_dia,
  p.piston_material,
  p.inlet,
  p.bleeder,
  p.notes,
  p.pdf_storage_path,
  p.needs_review,
  coalesce(
    json_agg(
      json_build_object(
        'make', va.make,
        'model', va.model,
        'year_start', va.year_start,
        'year_end', va.year_end
      ) order by va.make, va.model, va.year_start
    ) filter (where va.id is not null),
    '[]'
  ) as applications
from parts p
left join vehicle_applications va on va.part_id = p.id
group by p.id;

-- ---------------------------------------------------------------------
-- Supabase Storage buckets (run via Supabase dashboard or storage API,
-- not raw SQL, but noted here for completeness):
--   - "part-pdfs"    (private)  -> original PDF files
--   - "part-images"  (private or public, your call) -> extracted images
-- ---------------------------------------------------------------------
