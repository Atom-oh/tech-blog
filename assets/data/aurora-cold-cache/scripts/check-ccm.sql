-- Is CCM really warming the standby? (psql, rds_superuser, CREATE EXTENSION pg_buffercache)
-- warm_percent alone is not enough: it stays near 100 when CCM is on but sends nothing. Look into the reader's cache.

-- 1. writer: an error "Cluster Cache Manager is disabled" means CCM is off
SELECT buffers_sent_last_scan, buffers_found_last_scan,
       round((100 * (1.0 - buffers_sent_last_scan::float / nullif(buffers_found_last_scan, 0)))::numeric, 2) AS warm_percent
FROM aurora_ccm_status();

-- 2. writer and reader: shared_buffers must be equal. filled_pages counts pages of any table, so it only finds an empty reader:
--    a reader full of another table looks fine here. Query 3 decides.
SELECT current_setting('shared_buffers') AS shared_buffers, count(*) AS pages, count(relfilenode) AS filled_pages FROM pg_buffercache;

-- 3. writer and reader: how much of each table is in memory? (no rows = nothing is)
--    percent_of_table of the tables and indexes your service reads should be close on both servers. Raise LIMIT if one is missing.
SELECT c.relname, count(*) AS pages, round(100.0 * count(*) / greatest(c.relpages, 1), 1) AS percent_of_table
FROM pg_buffercache b JOIN pg_class c ON b.relfilenode = pg_relation_filenode(c.oid) AND b.reldatabase = (SELECT oid FROM pg_database WHERE datname = current_database())
WHERE c.relkind IN ('r', 'i', 'm') AND c.relnamespace NOT IN ('pg_catalog'::regnamespace, 'information_schema'::regnamespace)
GROUP BY c.relname, c.relpages ORDER BY pages DESC LIMIT 10;
