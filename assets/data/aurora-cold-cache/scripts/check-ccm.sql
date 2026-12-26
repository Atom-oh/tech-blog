-- Is CCM really warming the standby? Run the first query on the WRITER and the second on the READER (psql, rds_superuser).
-- warm_percent alone is not enough: it stays near 100 when CCM is on but sends nothing. Look into the reader's cache.

-- 1. writer: an error "Cluster Cache Manager is disabled" means CCM is off
SELECT buffers_sent_last_minute, buffers_found_last_minute, buffers_sent_last_scan, buffers_found_last_scan,
       round((100 * (1.0 - buffers_sent_last_scan::float / nullif(buffers_found_last_scan, 0)))::numeric, 2) AS warm_percent,
       (SELECT setting FROM pg_settings WHERE name = 'shared_buffers') AS shared_buffers
FROM aurora_ccm_status();

-- 2. both, then compare: how much of each table is in memory, and is shared_buffers the same?
SELECT c.relname, count(*) AS pages, round(100.0 * count(*) / greatest(c.relpages, 1), 1) AS percent_of_table,
       round(100.0 * count(*) FILTER (WHERE b.usagecount > 3) / count(*), 1) AS often_used, (SELECT setting FROM pg_settings WHERE name = 'shared_buffers') AS shared_buffers
FROM pg_buffercache b JOIN pg_class c ON b.relfilenode = pg_relation_filenode(c.oid) AND b.reldatabase = (SELECT oid FROM pg_database WHERE datname = current_database())
WHERE c.relkind IN ('r', 'i', 'm') AND c.relnamespace NOT IN ('pg_catalog'::regnamespace, 'information_schema'::regnamespace)
GROUP BY c.relname, c.relpages ORDER BY pages DESC LIMIT 10;
