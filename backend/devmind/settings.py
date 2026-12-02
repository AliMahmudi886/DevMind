import os
from pathlib import Path
from uuid import UUID

WORKSPACE = UUID("c6cc09fb-fe33-4e16-bc0d-e8ceec88f093")
OTHER_WORKSPACE = UUID("263fc59b-64b1-42eb-b528-3d853f20ce56")
ACTOR = UUID("8dc9a56d-0dcd-4be7-950d-4fac601d2706")
REPO = "northstar-fixture"
PROFILE = "fixture-v1"
ANALYZER_REVISION = "devmind-ast/1.1.0"
SNAPSHOTS = {
    "baseline": "0442b8749c142c06690793f2bc1236c2cfec13fa6355e5f2a89f8bcfebbbc684",
    "remediated": "530ee3644f205363fba455be418b2cb3c24a76e2b55b3d0e9227ab7af268d34d",
}
SPOOL = Path(os.environ.get("DEVMIND_SPOOL", "/spool"))
MAX_OUTPUT = 3 * 1024 * 1024
