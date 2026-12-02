CREATE ROLE devmind_api NOINHERIT LOGIN PASSWORD 'demo-api';
CREATE ROLE devmind_worker NOINHERIT LOGIN PASSWORD 'demo-worker';

CREATE SCHEMA devmind;
REVOKE ALL ON SCHEMA devmind FROM PUBLIC;
GRANT USAGE ON SCHEMA devmind TO devmind_api, devmind_worker;

CREATE TABLE devmind.workspaces (
    id uuid PRIMARY KEY,
    name text NOT NULL
);
CREATE TABLE devmind.memberships (
    workspace_id uuid NOT NULL REFERENCES devmind.workspaces(id),
    actor_id uuid NOT NULL,
    role text NOT NULL CHECK (role IN ('owner', 'member', 'viewer')),
    PRIMARY KEY (workspace_id, actor_id)
);
CREATE TABLE devmind.repositories (
    workspace_id uuid NOT NULL REFERENCES devmind.workspaces(id),
    name text NOT NULL,
    access_epoch integer NOT NULL DEFAULT 1,
    active boolean NOT NULL DEFAULT true,
    PRIMARY KEY (workspace_id, name)
);
CREATE TABLE devmind.jobs (
    id uuid PRIMARY KEY,
    workspace_id uuid NOT NULL,
    repository text NOT NULL,
    access_epoch integer NOT NULL,
    revision text NOT NULL CHECK (revision IN ('baseline', 'remediated')),
    profile text NOT NULL,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'complete', 'partial', 'failed', 'canceled')),
    attempts integer NOT NULL DEFAULT 0,
    fence uuid,
    lease_until timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    error text,
    FOREIGN KEY (workspace_id, repository) REFERENCES devmind.repositories(workspace_id, name),
    UNIQUE (workspace_id, repository, id)
);
CREATE UNIQUE INDEX one_active_job ON devmind.jobs (workspace_id, repository) WHERE status IN ('queued', 'running');
CREATE INDEX jobs_queue ON devmind.jobs (created_at) WHERE status IN ('queued', 'running');
CREATE TABLE devmind.scan_results (
    workspace_id uuid NOT NULL,
    repository text NOT NULL,
    job_id uuid NOT NULL,
    snapshot text NOT NULL,
    report jsonb NOT NULL,
    PRIMARY KEY (workspace_id, repository, job_id),
    FOREIGN KEY (workspace_id, repository, job_id) REFERENCES devmind.jobs(workspace_id, repository, id)
);
CREATE TABLE devmind.triage_events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    workspace_id uuid NOT NULL,
    repository text NOT NULL,
    job_id uuid NOT NULL,
    fingerprint text NOT NULL,
    actor_id uuid NOT NULL,
    state text NOT NULL CHECK (state IN ('open', 'acknowledged', 'dismissed')),
    reason text,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    CHECK (state <> 'dismissed' OR nullif(btrim(reason), '') IS NOT NULL),
    FOREIGN KEY (workspace_id, repository, job_id) REFERENCES devmind.scan_results(workspace_id, repository, job_id),
    FOREIGN KEY (workspace_id, actor_id) REFERENCES devmind.memberships(workspace_id, actor_id)
);
CREATE INDEX triage_lookup ON devmind.triage_events (workspace_id, repository, fingerprint, event_id DESC);

CREATE FUNCTION devmind.tenant() RETURNS uuid LANGUAGE sql STABLE
SET search_path = pg_catalog AS $$
    SELECT nullif(current_setting('devmind.workspace_id', true), '')::uuid
$$;
REVOKE ALL ON FUNCTION devmind.tenant() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION devmind.tenant() TO devmind_api, devmind_worker;

DO $$
DECLARE
    tab text;
BEGIN
    FOREACH tab IN ARRAY ARRAY['memberships', 'repositories', 'jobs', 'scan_results', 'triage_events']
    LOOP
        EXECUTE format('ALTER TABLE devmind.%I ENABLE ROW LEVEL SECURITY', tab);
        EXECUTE format('ALTER TABLE devmind.%I FORCE ROW LEVEL SECURITY', tab);
        EXECUTE format(
            'CREATE POLICY workspace_scope ON devmind.%I USING (workspace_id = devmind.tenant()) WITH CHECK (workspace_id = devmind.tenant())',
            tab
        );
    END LOOP;
END $$;

GRANT SELECT ON devmind.memberships, devmind.repositories, devmind.jobs, devmind.scan_results, devmind.triage_events TO devmind_api;
GRANT INSERT ON devmind.jobs, devmind.triage_events TO devmind_api;
GRANT SELECT ON devmind.repositories, devmind.jobs TO devmind_worker;
GRANT UPDATE ON devmind.jobs TO devmind_worker;
GRANT INSERT ON devmind.scan_results TO devmind_worker;

-- Cross-workspace dispatch releases routing information and an expiring fence only.
CREATE FUNCTION devmind.claim_job(claim_fence uuid)
RETURNS TABLE (id uuid, workspace_id uuid, repository text, revision text, access_epoch integer, attempts integer)
LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog AS $$
    WITH expired AS (
        UPDATE devmind.jobs
        SET status = 'failed', finished_at = now(), lease_until = NULL, fence = NULL,
            error = 'The scan timed out after repeated attempts.'
        WHERE status = 'running' AND lease_until <= now() AND attempts >= 3
    ), candidate AS (
        SELECT j.id
        FROM devmind.jobs j
        WHERE j.status = 'queued' OR (j.status = 'running' AND j.lease_until <= now() AND j.attempts < 3)
        ORDER BY j.created_at, j.id
        FOR UPDATE SKIP LOCKED LIMIT 1
    )
    UPDATE devmind.jobs j
    SET status = 'running', attempts = j.attempts + 1, fence = claim_fence,
        lease_until = now() + interval '40 seconds', error = NULL
    FROM candidate c WHERE j.id = c.id
    RETURNING j.id, j.workspace_id, j.repository, j.revision, j.access_epoch, j.attempts
$$;
REVOKE ALL ON FUNCTION devmind.claim_job(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION devmind.claim_job(uuid) TO devmind_worker;

CREATE FUNCTION devmind.lock_binding(target_repo text, target_epoch integer)
RETURNS boolean LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog AS $$
    SELECT EXISTS (
        SELECT 1 FROM devmind.repositories
        WHERE workspace_id = devmind.tenant() AND name = target_repo
          AND access_epoch = target_epoch AND active
        FOR SHARE
    )
$$;
REVOKE ALL ON FUNCTION devmind.lock_binding(text, integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION devmind.lock_binding(text, integer) TO devmind_worker;

INSERT INTO devmind.workspaces(id, name) VALUES
    ('c6cc09fb-fe33-4e16-bc0d-e8ceec88f093', 'Synthetic workspace'),
    ('263fc59b-64b1-42eb-b528-3d853f20ce56', 'Isolation fixture');
INSERT INTO devmind.memberships(workspace_id, actor_id, role) VALUES
    ('c6cc09fb-fe33-4e16-bc0d-e8ceec88f093', '8dc9a56d-0dcd-4be7-950d-4fac601d2706', 'member'),
    ('263fc59b-64b1-42eb-b528-3d853f20ce56', '8dc9a56d-0dcd-4be7-950d-4fac601d2706', 'viewer');
INSERT INTO devmind.repositories(workspace_id, name) VALUES
    ('c6cc09fb-fe33-4e16-bc0d-e8ceec88f093', 'northstar-fixture'),
    ('263fc59b-64b1-42eb-b528-3d853f20ce56', 'northstar-fixture');
