ALTER TABLE devmind.repositories
    ADD COLUMN github_id bigint,
    ADD COLUMN github_installation bigint,
    ADD COLUMN github_full_name text,
    ADD COLUMN default_branch text,
    ADD COLUMN last_verified_at timestamptz;
ALTER TABLE devmind.repositories ADD CONSTRAINT github_binding_shape CHECK (
    (github_id IS NULL AND github_installation IS NULL AND github_full_name IS NULL
        AND default_branch IS NULL AND last_verified_at IS NULL)
    OR (github_id IS NOT NULL AND github_id > 0 AND github_installation IS NOT NULL AND github_installation > 0
        AND github_full_name IS NOT NULL AND default_branch IS NOT NULL
        AND name = 'github:' || github_id::text)
);
CREATE UNIQUE INDEX one_active_github_repo_per_workspace ON devmind.repositories (workspace_id)
WHERE github_id IS NOT NULL AND active;
CREATE UNIQUE INDEX one_active_github_repo_cross_workspace ON devmind.repositories (github_id)
WHERE github_id IS NOT NULL AND active;
GRANT INSERT ON devmind.repositories TO devmind_api;
GRANT UPDATE (github_installation, github_full_name, default_branch, last_verified_at, access_epoch, active)
    ON devmind.repositories TO devmind_api;
GRANT UPDATE (default_branch,last_verified_at, access_epoch, active) ON devmind.repositories TO devmind_worker;

ALTER TABLE devmind.jobs DROP CONSTRAINT jobs_revision_check, DROP CONSTRAINT expected_snapshot_format;
ALTER TABLE devmind.jobs ADD COLUMN branch text, ADD COLUMN available_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE devmind.jobs ADD CONSTRAINT job_snapshot_source CHECK (
    (revision IN ('baseline', 'remediated') AND expected_snapshot ~ '^[0-9a-f]{64}$' AND branch IS NULL)
    OR (revision = 'github' AND expected_snapshot ~ '^[0-9a-f]{40}$' AND branch IS NOT NULL AND profile = 'github-public-v1' AND repository LIKE 'github:%')
);
CREATE UNIQUE INDEX github_job_snapshot ON devmind.jobs (workspace_id, repository, access_epoch, expected_snapshot, profile)
    WHERE revision = 'github' AND status IN ('queued', 'running', 'complete', 'partial');
GRANT UPDATE (status, finished_at, fence, lease_until, error) ON devmind.jobs TO devmind_api;

INSERT INTO devmind.workspaces (id,name) VALUES ('ae22ccfb-403b-493f-a35a-e8309bb475f0','GitHub public sandbox');
INSERT INTO devmind.memberships (workspace_id,actor_id,role)
VALUES ('ae22ccfb-403b-493f-a35a-e8309bb475f0','46adf2c5-be5d-4ed1-b94c-a96ad7adb2f2','owner');

CREATE OR REPLACE FUNCTION devmind.claim_job(claim_fence uuid)
RETURNS TABLE (id uuid, workspace_id uuid, repository text, revision text, access_epoch integer, attempts integer)
LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog AS $$
    WITH expired AS (
        UPDATE devmind.jobs
        SET status = 'failed', finished_at = now(), lease_until = NULL, fence = NULL,
            error = 'The scan timed out after repeated attempts.'
        WHERE status = 'running' AND lease_until <= now() AND attempts >= 3
    ), candidate AS (
        SELECT j.id FROM devmind.jobs j
        WHERE (j.status = 'queued' AND j.available_at <= now())
            OR (j.status = 'running' AND j.lease_until <= now() AND j.attempts < 3)
        ORDER BY j.created_at, j.id
        FOR UPDATE SKIP LOCKED LIMIT 1
    )
    UPDATE devmind.jobs j
    SET status = 'running', attempts = j.attempts + 1, fence = claim_fence,
        lease_until = now() + CASE WHEN j.revision = 'github' THEN interval '150 seconds' ELSE interval '40 seconds' END,
        error = NULL
    FROM candidate c WHERE j.id = c.id
    RETURNING j.id, j.workspace_id, j.repository, j.revision, j.access_epoch, j.attempts
$$;
