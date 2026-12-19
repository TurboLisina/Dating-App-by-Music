-- Только чтение. Набор DAM после миграции 003.
DO $$
BEGIN
    IF (SELECT count(*) FROM cities WHERE id BETWEEN 1 AND 272
        AND latitude IS NOT NULL AND longitude IS NOT NULL) <> 272 THEN
        RAISE EXCEPTION 'Missing city coordinates';
    END IF;
    IF dam_distance_km(0,0,0,0) <> 0 OR dam_distance_km(NULL,0,0,0) IS NOT NULL
       OR abs(dam_distance_km(0,0,0,1)-111.195) > 0.01 THEN
        RAISE EXCEPTION 'Invalid distance';
    END IF;
END $$;

SELECT c.name, round(dam_distance_km(p.latitude,p.longitude,c.latitude,c.longitude)::numeric, 1) AS km
FROM cities p CROSS JOIN cities c
WHERE p.id=1 AND c.id<>1 AND c.latitude IS NOT NULL AND c.longitude IS NOT NULL
ORDER BY km, c.id LIMIT 5;
