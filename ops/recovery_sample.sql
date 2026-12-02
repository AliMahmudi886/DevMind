INSERT INTO devmind.repositories(workspace_id,name,github_id,github_installation,github_full_name,default_branch)
VALUES ('ae22ccfb-403b-493f-a35a-e8309bb475f0','github:99',99,6,'synthetic/restore-test','main');
INSERT INTO devmind.jobs (id,workspace_id,repository,access_epoch,revision,profile,expected_snapshot,branch,status,finished_at)
VALUES ('ffacf14d-4881-4d08-9c46-aeb4383ef476','ae22ccfb-403b-493f-a35a-e8309bb475f0','github:99',1,
        'github','github-public-v1',repeat('1',40),'main','partial',now());
INSERT INTO devmind.scan_results(workspace_id,repository,job_id,snapshot,report)
VALUES ('ae22ccfb-403b-493f-a35a-e8309bb475f0','github:99','ffacf14d-4881-4d08-9c46-aeb4383ef476',
        repeat('1',40),'{"fixture":true}'::jsonb);
INSERT INTO devmind.triage_events(workspace_id,repository,job_id,fingerprint,actor_id,state)
VALUES ('ae22ccfb-403b-493f-a35a-e8309bb475f0','github:99','ffacf14d-4881-4d08-9c46-aeb4383ef476',
        repeat('0',64),'46adf2c5-be5d-4ed1-b94c-a96ad7adb2f2','acknowledged');
INSERT INTO devmind.github_deliveries(workspace_id,repository,access_epoch,delivery_id,payload_digest,event_kind)
VALUES ('ae22ccfb-403b-493f-a35a-e8309bb475f0','github:99',1,'7cbe98a6-89c8-4939-a5f6-50c68a555b3e',repeat('e',64),'push');
