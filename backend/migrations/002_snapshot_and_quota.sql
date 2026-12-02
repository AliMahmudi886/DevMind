ALTER TABLE devmind.jobs ADD COLUMN expected_snapshot text;
UPDATE devmind.jobs j
SET expected_snapshot = coalesce(
    (SELECT s.snapshot FROM devmind.scan_results s
     WHERE (s.workspace_id, s.repository, s.job_id) = (j.workspace_id, j.repository, j.id)),
    repeat('0', 64)
), profile = 'fixture-unpinned-v0'
WHERE j.profile = 'fixture-v1';
ALTER TABLE devmind.jobs
    ALTER COLUMN expected_snapshot SET NOT NULL,
    ADD CONSTRAINT expected_snapshot_format CHECK (expected_snapshot ~ '^[0-9a-f]{64}$'),
    ADD UNIQUE (workspace_id, repository, id, expected_snapshot);
ALTER TABLE devmind.scan_results
    ADD FOREIGN KEY (workspace_id, repository, job_id, snapshot)
    REFERENCES devmind.jobs(workspace_id, repository, id, expected_snapshot);

CREATE TABLE devmind.daily_scan_usage (
    workspace_id uuid NOT NULL REFERENCES devmind.workspaces(id),
    day date NOT NULL,
    admitted integer NOT NULL CHECK (admitted BETWEEN 1 AND 100),
    PRIMARY KEY (workspace_id, day)
);
ALTER TABLE devmind.daily_scan_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE devmind.daily_scan_usage FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_scope ON devmind.daily_scan_usage
    USING (workspace_id = devmind.tenant()) WITH CHECK (workspace_id = devmind.tenant());
GRANT SELECT, INSERT, UPDATE ON devmind.daily_scan_usage TO devmind_api;
