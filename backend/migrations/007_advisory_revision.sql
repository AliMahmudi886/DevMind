ALTER TABLE devmind.jobs ADD COLUMN advisory_revision text NOT NULL DEFAULT 'unavailable'
    CHECK (advisory_revision = 'unavailable' OR advisory_revision ~ '^osv-npm-v1-[0-9a-f]{64}$');
ALTER TABLE devmind.repositories ADD COLUMN github_advisory_revision text NOT NULL DEFAULT 'unavailable'
    CHECK (github_advisory_revision = 'unavailable' OR github_advisory_revision ~ '^osv-npm-v1-[0-9a-f]{64}$');
GRANT UPDATE (github_advisory_revision) ON devmind.repositories TO devmind_api,devmind_worker;

DROP INDEX devmind.github_job_snapshot;
CREATE UNIQUE INDEX github_job_snapshot ON devmind.jobs
    (workspace_id,repository,access_epoch,expected_snapshot,profile,advisory_revision)
    WHERE revision='github' AND status IN ('queued','running','complete','partial');
