-- ArcGIS JS Ep 01: vector tiles straight from PostGIS for Martin.
-- One MVT layer "buildings": points snapped to the tile grid and counted (n) at low zoom,
-- full detail (extent 4096) from z15.
CREATE OR REPLACE FUNCTION public.tiles_buildings(z integer, x integer, y integer)
RETURNS bytea AS $$
  WITH b AS (SELECT ST_TileEnvelope(z, x, y) AS e,
                    ST_Transform(ST_TileEnvelope(z, x, y), 4326) AS e4326),
  q AS (
    SELECT ST_AsMVTGeom(ST_Transform(p.geom, 3857), b.e,
                        CASE WHEN z >= 15 THEN 4096 ELSE 256 END, 8, true) AS geom,
           count(*)::int AS n
    FROM buildings p, b
    WHERE p.geom && b.e4326
    GROUP BY 1)
  SELECT ST_AsMVT(q, 'buildings', CASE WHEN z >= 15 THEN 4096 ELSE 256 END, 'geom')
  FROM q WHERE geom IS NOT NULL;
$$ LANGUAGE sql STABLE PARALLEL SAFE;
