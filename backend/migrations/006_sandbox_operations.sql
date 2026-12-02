ALTER TABLE devmind.repositories ADD COLUMN revoked_at timestamptz;
UPDATE devmind.repositories SET revoked_at=now() WHERE github_id IS NOT NULL AND NOT active;
ALTER TABLE devmind.repositories DROP CONSTRAINT github_binding_shape;
ALTER TABLE devmind.repositories ADD CONSTRAINT github_binding_shape CHECK (
    (github_id IS NULL AND github_installation IS NULL AND github_full_name IS NULL
      AND default_branch IS NULL AND last_verified_at IS NULL AND revoked_at IS NULL)
    OR (github_id IS NOT NULL AND github_id > 0 AND name = 'github:' || github_id::text AND (
        (active AND github_installation IS NOT NULL AND github_installation > 0
            AND github_full_name IS NOT NULL AND default_branch IS NOT NULL)
        OR (NOT active AND (
            (github_installation IS NOT NULL AND github_installation > 0
                AND github_full_name IS NOT NULL AND default_branch IS NOT NULL)
            OR (github_installation IS NULL AND github_full_name IS NULL AND default_branch IS NULL)
        ))
    ))
);

CREATE TABLE devmind.sandbox_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    workspace_id uuid NOT NULL REFERENCES devmind.workspaces(id),
    action text NOT NULL CHECK (action IN (
        'connected','revoked','scan_queued','scan_complete','scan_partial','scan_failed','scan_canceled',
        'triage_open','triage_acknowledged','triage_dismissed','purged','restore_quarantined')),
    occurred_at timestamptz NOT NULL DEFAULT now(),
    actor_kind text NOT NULL DEFAULT 'maintenance' CHECK (actor_kind IN ('api','worker','maintenance')),
    operation_id uuid,
    item_count integer
);
CREATE INDEX sandbox_audit_time ON devmind.sandbox_audit (workspace_id, occurred_at DESC);
ALTER TABLE devmind.sandbox_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE devmind.sandbox_audit FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_scope ON devmind.sandbox_audit
    USING (workspace_id = devmind.tenant()) WITH CHECK (workspace_id = devmind.tenant());
GRANT SELECT ON devmind.sandbox_audit TO devmind_api;

CREATE FUNCTION devmind.audit_sandbox_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    verb text;
    operation uuid;
BEGIN
    IF NEW.workspace_id <> 'ae22ccfb-403b-493f-a35a-e8309bb475f0'::uuid THEN RETURN NEW; END IF;
    IF TG_TABLE_NAME = 'repositories' THEN
        IF TG_OP = 'INSERT' AND NEW.active THEN verb := 'connected';
        ELSIF TG_OP = 'UPDATE' AND NEW.active IS DISTINCT FROM OLD.active THEN
            IF NEW.active THEN
                NEW.revoked_at := NULL;
                verb := 'connected';
            ELSE
                NEW.revoked_at := now();
                verb := 'revoked';
            END IF;
        END IF;
    ELSIF TG_TABLE_NAME = 'jobs' THEN
        operation := NEW.id;
        IF TG_OP = 'INSERT' AND NEW.status = 'queued' THEN verb := 'scan_queued';
        ELSIF TG_OP = 'UPDATE' AND NEW.status IS DISTINCT FROM OLD.status
                AND NEW.status IN ('complete','partial','failed','canceled') THEN
            verb := 'scan_' || NEW.status;
        END IF;
    ELSE
        operation := NEW.job_id;
        verb := 'triage_' || NEW.state;
    END IF;
    IF verb IS NOT NULL THEN
        INSERT INTO devmind.sandbox_audit(workspace_id,action,actor_kind,operation_id)
        VALUES (NEW.workspace_id,verb,CASE SESSION_USER WHEN 'devmind_api' THEN 'api'
            WHEN 'devmind_worker' THEN 'worker' ELSE 'maintenance' END,operation);
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION devmind.audit_sandbox_change() FROM PUBLIC;
CREATE TRIGGER sandbox_repository_audit BEFORE INSERT OR UPDATE OF active ON devmind.repositories
    FOR EACH ROW EXECUTE FUNCTION devmind.audit_sandbox_change();
CREATE TRIGGER sandbox_job_audit AFTER INSERT OR UPDATE OF status ON devmind.jobs
    FOR EACH ROW EXECUTE FUNCTION devmind.audit_sandbox_change();
CREATE TRIGGER sandbox_triage_audit AFTER INSERT ON devmind.triage_events
    FOR EACH ROW EXECUTE FUNCTION devmind.audit_sandbox_change();

CREATE TABLE devmind.sandbox_worker (
    workspace_id uuid PRIMARY KEY REFERENCES devmind.workspaces(id),
    seen_at timestamptz NOT NULL,
    parser_age_seconds integer CHECK (parser_age_seconds BETWEEN 0 AND 86400)
);
ALTER TABLE devmind.sandbox_worker ENABLE ROW LEVEL SECURITY;
ALTER TABLE devmind.sandbox_worker FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_scope ON devmind.sandbox_worker
    USING (workspace_id = devmind.tenant()) WITH CHECK (workspace_id = devmind.tenant());
GRANT SELECT ON devmind.sandbox_worker TO devmind_api,devmind_worker;
GRANT INSERT, UPDATE ON devmind.sandbox_worker TO devmind_worker;

CREATE FUNCTION devmind.purge_sandbox() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    workspace constant uuid := 'ae22ccfb-403b-493f-a35a-e8309bb475f0';
    target_jobs uuid[];
    results_count integer;
    changed integer;
BEGIN
    IF devmind.tenant() IS DISTINCT FROM workspace THEN RETURN 0; END IF;
    -- Match the writer lock order: repository, job, children.
    PERFORM 1 FROM devmind.repositories WHERE workspace_id=workspace ORDER BY name FOR UPDATE;
    SELECT array_agg(job.id) INTO target_jobs
    FROM (
        SELECT j.id FROM devmind.jobs j
        JOIN devmind.repositories r ON (r.workspace_id,r.name)=(j.workspace_id,j.repository)
        LEFT JOIN devmind.scan_results s
          ON (s.workspace_id,s.repository,s.job_id)=(j.workspace_id,j.repository,j.id)
        WHERE j.workspace_id=workspace AND j.status IN ('complete','partial','failed','canceled')
          AND (
            (j.access_epoch<>r.access_epoch AND (r.active OR r.revoked_at <= now()-interval '24 hours'))
            OR (s.job_id IS NOT NULL AND j.finished_at <= now()-interval '90 days')
            OR (s.job_id IS NULL AND j.finished_at <= now()-interval '30 days')
          )
        ORDER BY j.created_at,j.id LIMIT 500
        FOR UPDATE OF j
    ) job;
    DELETE FROM devmind.triage_events WHERE workspace_id=workspace AND job_id=ANY(target_jobs);
    DELETE FROM devmind.scan_results WHERE workspace_id=workspace AND job_id=ANY(target_jobs);
    DELETE FROM devmind.jobs WHERE workspace_id=workspace AND id=ANY(target_jobs);
    GET DIAGNOSTICS results_count=ROW_COUNT;
    DELETE FROM devmind.github_deliveries d USING devmind.repositories r
        WHERE (d.workspace_id,d.repository)=(r.workspace_id,r.name) AND d.workspace_id=workspace
          AND d.access_epoch<>r.access_epoch AND (r.active OR r.revoked_at <= now()-interval '24 hours');
    GET DIAGNOSTICS changed=ROW_COUNT;
    results_count := results_count+changed;
    UPDATE devmind.repositories SET github_installation=NULL,github_full_name=NULL,default_branch=NULL
        WHERE workspace_id=workspace AND NOT active AND revoked_at <= now()-interval '24 hours'
          AND github_installation IS NOT NULL;
    GET DIAGNOSTICS changed=ROW_COUNT;
    results_count := results_count+changed;
    DELETE FROM devmind.daily_scan_usage WHERE workspace_id=workspace AND day < (now() AT TIME ZONE 'UTC')::date-30;
    DELETE FROM devmind.sandbox_audit WHERE workspace_id=workspace AND occurred_at < now()-interval '90 days';
    IF results_count>0 THEN
        INSERT INTO devmind.sandbox_audit(workspace_id,action,item_count) VALUES (workspace,'purged',results_count);
    END IF;
    RETURN results_count;
END $$;
REVOKE ALL ON FUNCTION devmind.purge_sandbox() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION devmind.purge_sandbox() TO devmind_worker;
