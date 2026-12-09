-- ArcGIS JS + PostGIS, Episode 2: straight from an enterprise geodatabase in PostgreSQL.
--
-- CONCEPT: NOT TESTED HERE. We had no enterprise geodatabase for this episode (public servers only).
-- Check every name against your own geodatabase and Esri's documentation before running anything.
-- Run on a COPY or a read replica, never on the production geodatabase.
--
-- Step 0. Which geometry type does your feature class use?
--   PG_GEOMETRY  -> the shape column is already a PostGIS geometry: copy tables (ogr2ogr PG -> PG, pg_dump -t).
--   ST_GEOMETRY  -> the shape column is Esri's sde.st_geometry type: convert it to WKB with Esri's functions,
--                   which only exist where Esri's st_geometry library is installed (the geodatabase server).
SELECT f_table_schema, f_table_name, f_geometry_column, srid, type FROM public.geometry_columns;   -- PostGIS-typed layers
SELECT table_name, column_name, udt_schema, udt_name
FROM information_schema.columns WHERE udt_name = 'st_geometry';                                    -- Esri-typed layers

-- Step 1 (ST_GEOMETRY only). Export with Esri's functions as WKB + SRID, on the geodatabase server:
--   sde.st_asbinary(shape)  -> WKB bytes
--   sde.st_srid(shape)      -> Esri SRID; map it to an EPSG code via sde.st_spatial_references (auth_srid)
CREATE TABLE export_trees AS
SELECT t.objectid, t.globalid, t.sci_nm, t.condition, t.date_plant,
       sde.st_asbinary(t.shape) AS wkb, sr.auth_srid AS epsg
FROM ddot.ufa_trees t
JOIN sde.st_spatial_references sr ON sr.srid = sde.st_srid(t.shape);

-- Step 2. In PostGIS (after copying export_trees across, e.g. with pg_dump -t export_trees):
CREATE TABLE trees AS
SELECT objectid, globalid::uuid, sci_nm, condition, date_plant,
       ST_SetSRID(ST_GeomFromWKB(wkb), epsg) AS geom
FROM export_trees;

-- Step 3. Versioned data (traditional versioning): edits that are not posted and compressed live in the
-- delta tables (a<registration_id> adds, d<registration_id> deletes), NOT in the base table.
-- Read through the versioned view instead, at the version you want:
--   SELECT sde.sde_set_current_version('SDE.DEFAULT');
--   SELECT ... FROM ddot.ufa_trees_evw;      -- the "_evw" view shows base + deltas for that version
-- Branch versioning keeps every edit as a row with GDB_FROM_DATE / GDB_IS_DELETE / GDB_BRANCH_ID columns:
-- copy only current, non-deleted rows of the default branch, or read it through the feature service (pull_feature_service.py).

-- Step 4. Coded-value domains are not in the table: they are XML in sde.gdb_items.definition.
-- The feature service JSON is the easiest place to read them (pull_feature_service.py builds <table>_domains from it).
