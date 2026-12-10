-- Exact row count of every table in the public schema, one "table<TAB>rows" line each.
-- Run at backup time (saved inside the encrypted backup) and again on the restored
-- database: the two lists must match (docs/runbooks/backup-restore.md).
SELECT table_name,
       (xpath('/row/n/text()',
              query_to_xml(format('SELECT count(*) AS n FROM public.%I', table_name), false, true, '')
       ))[1]::text::bigint AS row_count
FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
  AND table_name <> 'django_session'  -- sessions are not backed up (live login keys)
ORDER BY table_name;
