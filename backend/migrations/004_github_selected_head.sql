ALTER TABLE devmind.repositories
    ADD COLUMN github_head text CHECK (github_head IS NULL OR (github_id IS NOT NULL AND github_head ~ '^[0-9a-f]{40}$'));
GRANT UPDATE (github_head) ON devmind.repositories TO devmind_api, devmind_worker;
