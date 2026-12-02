from copy import deepcopy

import pytest

from devmind.github_pr import annotate, inspect_pull
from devmind.github_provider import GitHubError

BASE, MERGE, HEAD, NEXT = [char * 40 for char in 'abcd']
REPO = {"github_full_name": "octocat/sandbox", "github_id": 88}
FILES = [
    {"filename": "src/handled.ts", "status": "modified"},
    {"filename": "src/new.ts", "status": "added"},
    {"filename": "tests/pr.test.ts", "status": "modified"},
    {"filename": "vendor/generated.ts", "status": "modified"},
    {"filename": "src/removed.ts", "status": "removed"},
]

class Provider:
    def __init__(self):
        self.payload = {
            "number": 17, "title": "Public sandbox PR", "changed_files": len(FILES),
            "base": {"sha": BASE, "repo": {"id": 88}, "ref": "main"},
            "head": {"sha": HEAD, "repo": {"id": 88}, "ref": "feature"},
        }
        self.calls = []
        self.entries = FILES
        self.changed = False
        self.unavailable = False

    def pull(self, name, token, number):
        assert (name, token, number) == ("octocat/sandbox", "synthetic", 17)
        data = deepcopy(self.payload)
        if self.changed and self.calls:
            data["head"]["sha"] = NEXT
        return data

    def compare_commits(self, name, token, base, head):
        self.calls.append((base, head))
        if self.unavailable:
            raise GitHubError("Commit unavailable.")
        return {"base_commit": {"sha": base}, "merge_base_commit": {"sha": MERGE},
                "status": "diverged" if base == BASE else "ahead", "files": self.entries}

def test_verified_merge_base_changed_modules_and_evidence():
    provider = Provider()
    result = inspect_pull(provider, REPO, "synthetic", 17)
    assert provider.calls == [(BASE, HEAD), (MERGE, HEAD)]
    assert not result["issues"] and result["merge_base"] == MERGE
    assert sum(file["module"] for file in result["files"]) == 5
    assert sum(file["test"] for file in result["files"]) == 1

    def evidence(path, identifier):
        return {"fingerprint": identifier, "path": path, "title": "Large function",
                "rule": "TS.FUNCTION_SIZE", "start": 10, "end": 70}

    def report(nodes, findings, status="complete"):
        return {"graph": {"nodes": nodes}, "coverage": {"excludedPaths": ["vendor"]},
                "findings": findings, "status": status, "analyzer": "ast", "compiler": "test", "advisory": "index"}

    previous = report(["src/handled.ts", "src/removed.ts"],
                      [evidence("src/handled.ts", "old"), evidence("src/removed.ts", "removed")])
    current = report(["src/handled.ts", "src/new.ts"], [evidence("src/new.ts", "new")])
    annotate(result, previous, current)
    states = {file["path"]: file["head_status"] for file in result["files"]}
    assert states == {"src/handled.ts": "scanned_clear", "src/new.ts": "scanned_findings",
                      "tests/pr.test.ts": "unscanned", "vendor/generated.ts": "excluded", "src/removed.ts": "absent"}
    comparison = result["comparison"]
    assert comparison["new"][0]["url"] == f"https://github.com/octocat/sandbox/blob/{HEAD}/src/new.ts#L10-L70"
    assert {item["snapshot"] for item in comparison["resolved"]} == {MERGE}
    assert result["files"][-1]["url"].endswith(f"{MERGE}/src/removed.ts")
    annotate(result, previous, {**current, "status": "partial"})
    assert not result["comparison"]["resolved"] and len(result["comparison"]["unverified"]) == 2

def test_fork_unavailable_commits_and_moved_head_return_no_stale_diff():
    provider = Provider()
    provider.payload["head"]["repo"] = {"id": 9}
    assert "fork" in inspect_pull(provider, REPO, "synthetic", 17)["issues"][0]
    assert not provider.calls
    provider.payload["head"]["repo"] = {"id": 88}
    provider.unavailable = True
    assert "could not verify" in inspect_pull(provider, REPO, "synthetic", 17)["issues"][0]
    provider.unavailable = False
    provider.calls.clear()
    provider.changed = True
    result = inspect_pull(provider, REPO, "synthetic", 17)
    assert result["head"] == NEXT and not result["files"] and not result["merge_base"]
    assert "changed during retrieval" in result["issues"][0]

def test_truncated_diff_and_mismatched_target_repository():
    provider = Provider()
    provider.payload["changed_files"] = 310
    provider.entries = [{"filename": f"src/file-{n}.ts", "status": "modified"} for n in range(300)]
    result = inspect_pull(provider, REPO, "synthetic", 17)
    assert len(result["files"]) == 300 and "truncated" in result["issues"][0]
    provider.payload["base"]["repo"]["id"] = 500
    with pytest.raises(GitHubError, match="outside"):
        inspect_pull(provider, REPO, "synthetic", 17)
