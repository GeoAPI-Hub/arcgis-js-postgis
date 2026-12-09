-- ArcGIS JS + PostGIS, Episode 2: serve the migrated trees as vector tiles (Martin), like Episode 1.
-- One MVT layer "trees". Below z15: trees snapped to a grid and counted (n). From z15: every tree with its
-- condition and species, labels taken from the domains (trees_labeled).
CREATE OR REPLACE FUNCTION public.tiles_trees(z integer, x integer, y integer)
RETURNS bytea AS $$
  WITH b AS (SELECT ST_TileEnvelope(z, x, y) AS e,
                    ST_Transform(ST_TileEnvelope(z, x, y), 26985) AS e_local),   -- the layer's own SRID (Maryland State Plane, m)
  q AS (
    SELECT ST_AsMVTGeom(ST_Transform(t.geom, 3857), b.e, 256, 8, true) AS geom,
           count(*)::int AS n, NULL::text AS condition, NULL::text AS species
    FROM trees t, b
    WHERE z < 15 AND t.geom && b.e_local
    GROUP BY 1
    UNION ALL
    SELECT ST_AsMVTGeom(ST_Transform(t.geom, 3857), b.e, 4096, 64, true),
           1, coalesce(nullif(t.condition, ''), 'Unknown'), t.cmmn_nm
    FROM trees_labeled t, b
    WHERE z >= 15 AND t.geom && b.e_local)
  SELECT ST_AsMVT(q, 'trees', CASE WHEN z >= 15 THEN 4096 ELSE 256 END, 'geom')
  FROM q WHERE geom IS NOT NULL;
$$ LANGUAGE sql STABLE PARALLEL SAFE;
