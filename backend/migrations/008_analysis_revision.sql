ALTER TABLE devmind.jobs ADD COLUMN analysis_revision text NOT NULL DEFAULT 'devmind-ast/1.0.0'
    CHECK (analysis_revision IN ('devmind-ast/1.0.0','devmind-ast/1.1.0'));
ALTER TABLE devmind.repositories ADD COLUMN github_analysis_revision text NOT NULL DEFAULT 'devmind-ast/1.0.0'
    CHECK (github_analysis_revision IN ('devmind-ast/1.0.0','devmind-ast/1.1.0'));
GRANT UPDATE (github_analysis_revision) ON devmind.repositories TO devmind_api,devmind_worker;

DROP INDEX devmind.github_job_snapshot;
CREATE UNIQUE INDEX github_job_snapshot ON devmind.jobs
    (workspace_id,repository,access_epoch,expected_snapshot,profile,advisory_revision,analysis_revision)
    WHERE revision='github' AND status IN ('queued','running','complete','partial');
