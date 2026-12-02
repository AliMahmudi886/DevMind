ALTER TABLE devmind.repositories ADD COLUMN github_head_checked_at timestamptz;
GRANT UPDATE (github_head_checked_at) ON devmind.repositories TO devmind_api, devmind_worker;
GRANT INSERT ON devmind.jobs TO devmind_worker;
GRANT SELECT, INSERT, UPDATE ON devmind.daily_scan_usage TO devmind_worker;

CREATE TABLE devmind.github_deliveries (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    workspace_id uuid NOT NULL,
    repository text NOT NULL,
    access_epoch integer NOT NULL,
    delivery_id uuid NOT NULL,
    payload_digest text NOT NULL CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
    event_kind text NOT NULL CHECK (event_kind IN ('push', 'access')),
    received_at timestamptz NOT NULL DEFAULT now(),
    processed_at timestamptz,
    UNIQUE (workspace_id, delivery_id),
    UNIQUE (workspace_id, repository, access_epoch, payload_digest),
    FOREIGN KEY (workspace_id, repository) REFERENCES devmind.repositories(workspace_id, name)
);
CREATE INDEX github_delivery_pending ON devmind.github_deliveries (workspace_id, seq)
    WHERE processed_at IS NULL;
ALTER TABLE devmind.github_deliveries ENABLE ROW LEVEL SECURITY;
ALTER TABLE devmind.github_deliveries FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_scope ON devmind.github_deliveries
    USING (workspace_id = devmind.tenant()) WITH CHECK (workspace_id = devmind.tenant());
GRANT SELECT, INSERT ON devmind.github_deliveries TO devmind_api;
GRANT SELECT, DELETE ON devmind.github_deliveries TO devmind_worker;
GRANT UPDATE (processed_at) ON devmind.github_deliveries TO devmind_worker;
