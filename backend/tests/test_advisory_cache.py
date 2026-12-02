from hashlib import sha256
import json
import time
from zipfile import ZipFile

import pytest

from devmind.advisory_cache import FORMAT, UNAVAILABLE, build_index, freshly_selected, stage_index

def test_advisory_import_pin_and_expiry(tmp_path, monkeypatch):
    destination = tmp_path / "cache"
    source = tmp_path / "npm.zip"
    known = {"id": "TEST-REV-1", "database_specific": {"severity": "MODERATE"}, "details": "discard this prose",
             "affected": [{"package": {"ecosystem": "npm", "name": "sample-lib"},
                           "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "1.2.0"}]}]}]}
    uncertain = {"id": "TEST-REV-2", "affected": [{"package": {"ecosystem": "npm", "name": "sample-lib"},
                                                  "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "not-a-version"}]}]}]}
    withdrawn = {**known, "id": "TEST-OLD", "withdrawn": "2026-01-01T00:00:00Z"}
    with ZipFile(source, "w") as archive:
        for index, record in enumerate([known, uncertain, withdrawn]):
            archive.writestr(f"{index}.json", json.dumps(record))
    built = build_index(source, destination)
    revision = built["revision"]
    assert built["packages"] == built["records"] == 1
    assert build_index(source, destination)["revision"] == revision
    monkeypatch.setenv("DEVMIND_ADVISORY_DIR", str(destination))
    assert freshly_selected() == revision
    staged = tmp_path / "staged.json"
    stage_index(revision, staged)
    assert revision == FORMAT + sha256(staged.read_bytes()).hexdigest()
    value = json.loads(staged.read_bytes())
    assert value["packages"]["sample-lib"][0]["severity"] == "medium"
    assert value["unsupported"] == ["sample-lib"]
    assert "discard this prose" not in staged.read_text()

    (destination / "current.json").write_text(json.dumps({**built, "refreshed_at": int(time.time()) - 175000}))
    assert freshly_selected() == UNAVAILABLE

    (destination / (revision + ".json")).write_text("{}")
    with pytest.raises(ValueError, match="digest"):
        stage_index(revision, tmp_path / "invalid.json")
