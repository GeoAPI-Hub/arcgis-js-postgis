-- ArcGIS JS + PostGIS, Episode 2: check a migrated layer in PostGIS.
-- Tested on DC's street trees (tables from pull_feature_service.py: trees, trees_published, trees_domains, trees_labeled).
-- Adapt the table and column names to your layer.
SET timezone = 'UTC';

-- 1. Rows and keys. pull_feature_service.py already compared every object ID with the server (see <table>_report.json).
SELECT count(*) AS rows, count(DISTINCT objectid) AS distinct_ids, count(DISTINCT globalid) AS distinct_globalids FROM trees;

-- 2. Coded-value domains: which ones store a code that is not the label?
SELECT field, count(*) AS codes, count(*) FILTER (WHERE code <> label) AS code_differs_from_label
FROM trees_domains GROUP BY field ORDER BY code_differs_from_label DESC, field;

-- ...and what that means in the data (canopy_keeper 2 = 'No')
SELECT t.canopy_keeper AS raw, l.canopy_keeper AS label, count(*)
FROM trees t JOIN trees_labeled l USING (objectid)
GROUP BY 1, 2 ORDER BY 3 DESC;

-- 3. Dates that cannot be right (typos survive any migration: fix them as data QA afterwards)
SELECT 'date_plant' AS field, min(date_plant), max(date_plant),
       count(*) FILTER (WHERE date_plant < '1900-01-01' OR date_plant > now()) AS suspicious FROM trees
UNION ALL
SELECT 'conditiodt', min(conditiodt), max(conditiodt),
       count(*) FILTER (WHERE conditiodt < '1900-01-01' OR conditiodt > now()) FROM trees;

-- 4. Empty strings vs NULL (the working layer stores '' where the published copy stores NULL)
SELECT count(*) FILTER (WHERE condition = '') AS empty_string, count(*) FILTER (WHERE condition IS NULL) AS null_value FROM trees;

-- 5. Two copies of the "same" layer: compare by GlobalID, never by OBJECTID
SELECT
  (SELECT count(*) FROM trees d WHERE NOT EXISTS (SELECT 1 FROM trees_published p WHERE p.globalid = d.globalid)) AS only_in_working,
  (SELECT count(*) FROM trees_published p WHERE NOT EXISTS (SELECT 1 FROM trees d WHERE d.globalid = p.globalid)) AS only_in_published,
  (SELECT count(*) FROM trees d JOIN trees_published p USING (objectid)) AS same_objectid_rows,
  (SELECT max(last_edited_date) FROM trees) AS working_last_edit,
  (SELECT max(last_edited_date) FROM trees_published) AS published_last_edit;

-- real attribute changes, treating '' and NULL as the same
SELECT count(*) AS condition_changed,
       count(*) FILTER (WHERE d.last_edited_date > (SELECT max(last_edited_date) FROM trees_published)) AS edited_after_published_copy
FROM trees d JOIN trees_published p USING (globalid)
WHERE coalesce(nullif(d.condition, ''), '~') <> coalesce(nullif(p.condition, ''), '~');

-- 6. Spatial: valid geometry, the expected SRID, and a sane extent
SELECT Find_SRID('public', 'trees', 'geom') AS srid, count(*) FILTER (WHERE NOT ST_IsValid(geom)) AS invalid,
       ST_Extent(ST_Transform(geom, 4326)) AS extent_lonlat FROM trees;
