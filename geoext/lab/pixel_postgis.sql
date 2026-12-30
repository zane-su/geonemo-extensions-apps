-- Spatial lookup prototype for the local UTM 11N tile. All objects are session-local.
-- Use psql with ON_ERROR_STOP. Nothing is published to GeoNeMo or persisted.
BEGIN;
SET LOCAL statement_timeout = '10s';
CREATE TEMP TABLE px_space (
  space_id text PRIMARY KEY,
  model_id text NOT NULL,
  revision text NOT NULL,
  mode text NOT NULL CHECK (mode IN ('per_date','joint')),
  dim int NOT NULL CHECK (dim>0),
  metric text NOT NULL CHECK (metric IN ('cosine','l2')),
  preprocessing jsonb NOT NULL
) ON COMMIT DROP;
CREATE TEMP TABLE px_grid (
  grid_id text PRIMARY KEY,
  srid int NOT NULL,
  affine float8[] NOT NULL CHECK (cardinality(affine)=6),
  width int NOT NULL CHECK(width>0),
  height int NOT NULL CHECK(height>0),
  footprint geometry(Polygon,4326) NOT NULL
) ON COMMIT DROP;
CREATE INDEX px_gist ON px_grid USING gist(footprint);
CREATE TEMP TABLE px_layer (
  asset_id text PRIMARY KEY,
  project_id text NOT NULL,
  space_id text NOT NULL REFERENCES px_space,
  grid_id text NOT NULL REFERENCES px_grid,
  source_key text NOT NULL,
  period daterange NOT NULL CHECK (NOT isempty(period)),
  source_dates date[] NOT NULL CHECK (cardinality(source_dates)>0),
  zarr_key text NOT NULL,
  slot int NOT NULL CHECK(slot>=0),
  status text NOT NULL CHECK(status IN ('building','ready','retired','failed')),
  UNIQUE(project_id,space_id,grid_id,source_key,slot)
) ON COMMIT DROP;
CREATE INDEX px_filter ON px_layer (project_id,space_id,grid_id) WHERE status='ready';
CREATE INDEX px_time ON px_layer USING gist(period) WHERE status='ready';
CREATE TEMP TABLE px_job (
  project_id text NOT NULL,
  job_id text NOT NULL,
  asset_id text REFERENCES px_layer,
  roi_ref text,
  PRIMARY KEY(project_id,job_id,asset_id)
) ON COMMIT DROP;
-- Fixture names are symbolic stand-ins for full content hashes.
INSERT INTO px_space VALUES
('oe','OlmoEarth-1.3-Base','9e9e918a','per_date',128,'cosine','{"encoder_patch":4,"location_query":1}'),
('ts','TESSERA-v2-Nano','bd08c90b','joint',128,'cosine','{"input":"S2"}');
INSERT INTO px_grid VALUES ('r6528_c9344',32611,ARRAY[10,0,393440,0,-10,3734760],128,128,
 ST_Transform(ST_MakeEnvelope(393440,3733480,394720,3734760,32611),4326));
INSERT INTO px_layer VALUES
('o1','default','oe','r6528_c9344','input','[2026-10-04,2026-10-05)',ARRAY[date '2026-10-04'],'oe.zarr',0,'ready'),
('o2','default','oe','r6528_c9344','input','[2026-10-09,2026-10-10)',ARRAY[date '2026-10-09'],'oe.zarr',1,'ready'),
('t1','default','ts','r6528_c9344','input','[2026-10-04,2026-10-25)',
 ARRAY[date '2026-10-04',date '2026-10-09',date '2026-10-14',date '2026-10-19',date '2026-10-24'],'ts.zarr',0,'ready');
-- First reduce by project, compatible vector space, time and geographic footprint.
-- The integer formula here is for north-up grids only. Use the full inverse affine in general.
WITH q AS (
  SELECT ST_Transform(ST_SetSRID(ST_Point(394475,3734015),32611),4326) AS pt, date '2026-10-04' AS day
), matched AS (
  SELECT l.asset_id,g.*,ST_Transform(q.pt,g.srid) AS xy
  FROM px_layer l JOIN px_grid g USING(grid_id) CROSS JOIN q
  WHERE l.project_id='default' AND l.status='ready' AND l.space_id='oe'
    AND l.period @> q.day AND q.day=ANY(l.source_dates) AND ST_Intersects(g.footprint,q.pt)
), pixels AS (
  SELECT asset_id,width,height,
    floor((ST_X(xy)-affine[3])/affine[1])::int AS col,
    floor((ST_Y(xy)-affine[6])/affine[5])::int AS row FROM matched
)
SELECT asset_id,row,col FROM pixels WHERE row>=0 AND row<height AND col>=0 AND col<width;
ROLLBACK;
