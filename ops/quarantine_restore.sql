-- Use only inside an isolated restore database. Leave quarantine enabled afterward.
DO $guard$
DECLARE
    name text := current_database();
    workspace constant uuid := 'ae22ccfb-403b-493f-a35a-e8309bb475f0';
    jobs_removed integer;
BEGIN
    IF name !~ '^devmind_restore_[a-f0-9]{12}$' THEN
        RAISE EXCEPTION 'Quarantine requires an isolated devmind_restore_<12 lowercase hex> database';
    END IF;
    EXECUTE format('ALTER DATABASE %I SET devmind.quarantined = %L',name,'on');
    -- No application sessions are permitted in the isolated restore database.
    EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM PUBLIC, devmind_api, devmind_worker',name);

    DELETE FROM devmind.triage_events WHERE workspace_id=workspace;
    DELETE FROM devmind.scan_results WHERE workspace_id=workspace;
    DELETE FROM devmind.jobs WHERE workspace_id=workspace;
    GET DIAGNOSTICS jobs_removed=ROW_COUNT;
    DELETE FROM devmind.github_deliveries WHERE workspace_id=workspace;
    DELETE FROM devmind.daily_scan_usage WHERE workspace_id=workspace;
    DELETE FROM devmind.sandbox_worker WHERE workspace_id=workspace;
    DELETE FROM devmind.sandbox_audit WHERE workspace_id=workspace;
    UPDATE devmind.repositories
       SET active=false, access_epoch=access_epoch+1, github_head=NULL, github_head_checked_at=NULL,github_advisory_revision='unavailable',github_analysis_revision='devmind-ast/1.0.0',
           last_verified_at=NULL,github_installation=NULL,github_full_name=NULL,default_branch=NULL
       WHERE workspace_id=workspace AND github_id IS NOT NULL;
    INSERT INTO devmind.sandbox_audit(workspace_id,action,item_count)
    VALUES (workspace,'restore_quarantined',jobs_removed);
END $guard$;
