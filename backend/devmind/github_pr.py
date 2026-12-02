import re
from urllib.parse import quote

from .github_provider import COMMIT, GitHubError

FILE_LIMIT = 300
COUNTED_STATUSES = {"added", "removed", "modified", "renamed", "copied", "changed", "unchanged"}
MODULE = re.compile(r"\.(?:[cm]?[jt]s|[jt]sx)$", re.I)
TEST = re.compile(r"(?:^|/)(?:__tests__|tests?|specs?)/|(?:[.]test|[.]spec)\.(?:[cm]?[jt]s|[jt]sx)$", re.I)

def digest(value):
    return value if isinstance(value, str) and COMMIT.fullmatch(value) else None

def nested_digest(value):
    return digest(value.get("sha")) if isinstance(value, dict) else None

def side(value):
    if not isinstance(value, dict):
        return None, None, None
    repo = value.get("repo")
    repo_id = repo.get("id") if isinstance(repo, dict) and repo.get("private") is not True else None
    ref = value.get("ref")
    return nested_digest(value), repo_id if type(repo_id) is int else None, ref if isinstance(ref, str) else None

def normalized_pull(payload, number, repo_id):
    if type(payload.get("number")) is not int or payload["number"] != number:
        raise GitHubError("GitHub returned a different pull request.")
    base, base_id, base_ref = side(payload.get("base"))
    if base_id != repo_id:
        raise GitHubError("The pull request is outside the selected repository.")
    head, head_id, head_ref = side(payload.get("head"))
    count = payload.get("changed_files")
    title = payload.get("title")
    return {
        "number": number, "title": title[:250] if isinstance(title, str) else "",
        "base": base, "head": head, "base_ref": base_ref, "head_ref": head_ref,
        "head_repo": head_id, "total_files": count if type(count) is int and count >= 0 else None,
    }

def path_name(value):
    if not isinstance(value, str) or not value or len(value) > 1024:
        return None
    if any(ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
        return None
    if "\\" in value or any(part in {"", ".", ".."} for part in value.split("/")):
        return None
    return value

def inspect_pull(github, repository, token, number):
    name, repo_id = repository["github_full_name"], repository["github_id"]
    result = normalized_pull(github.pull(name, token, number), number, repo_id)
    result.update(repository=name, merge_base=None, files=[], issues=[], comparison=None)
    issues = result["issues"]
    base, head = result["base"], result["head"]
    if result["head_repo"] != repo_id:
        issues.append("The head is a fork or its repository is unavailable. File and scan comparison is unavailable.")
        return result
    if not base or not head:
        issues.append("At least one commit SHA is unavailable.")
        return result
    try:
        pair = github.compare_commits(name, token, base, head)
        merge = nested_digest(pair.get("merge_base_commit"))
        if nested_digest(pair.get("base_commit")) != base or not merge:
            issues.append("GitHub did not verify the merge base for these commits.")
            return result
        diff = pair if merge == base else github.compare_commits(name, token, merge, head)
        if (nested_digest(diff.get("base_commit")) != merge or nested_digest(diff.get("merge_base_commit")) != merge
                or diff.get("status") not in {"ahead", "identical"}):
            issues.append("GitHub did not verify the file comparison against the merge base.")
            return result
        latest = normalized_pull(github.pull(name, token, number), number, repo_id)
    except GitHubError as error:
        issues.append("GitHub could not verify the commits or their file scope. " + str(error))
        return result
    if any(result[key] != latest[key] for key in ("base", "head", "head_repo", "base_ref", "head_ref", "total_files")):
        result.update(latest)
        issues.append("The pull request changed during retrieval. Load it again to get the current comparison.")
        return result

    result["merge_base"] = merge
    entries = diff.get("files")
    if not isinstance(entries, list):
        issues.append("GitHub did not provide a changed-file list.")
        return result
    if len(entries) >= FILE_LIMIT or result["total_files"] != len(entries):
        issues.append("The changed-file list may be truncated or cannot be reconciled with GitHub’s reported total.")

    files, seen = result["files"], set()
    for entry in entries[:FILE_LIMIT]:
        if not isinstance(entry, dict):
            continue
        path = path_name(entry.get("filename"))
        status = entry.get("status")
        previous = path_name(entry.get("previous_filename")) if status in ("renamed", "copied") else None
        if (not path or path in seen or not isinstance(status, str) or status not in COUNTED_STATUSES
                or status in {"renamed", "copied"} and not previous):
            continue
        seen.add(path)
        # A rename may move a module or test out of its old directory.
        files.append({
            "path": path, "previous_path": previous if status in {"renamed", "copied"} else None, "status": status,
            "test": bool(TEST.search(path) or previous and TEST.search(previous)),
            "module": bool(MODULE.search(path) or previous and MODULE.search(previous)),
        })
    if len(files) < min(len(entries), FILE_LIMIT):
        issues.append("Some file entries were invalid or duplicated and were omitted.")
    return result

def source_url(repository, sha, path, start=None, end=None):
    anchor = f"#L{start}" if start else ""
    if start and end and end != start:
        anchor += f"-L{end}"
    return f"https://github.com/{repository}/blob/{sha}/{quote(path, safe='/')}{anchor}"

def indexed(report):
    if not report:
        return set(), set(), {}
    return (set(report["graph"]["nodes"]), set(report["coverage"]["excludedPaths"]),
            {finding["fingerprint"]: finding for finding in report["findings"]})

def file_state(path, nodes, excluded, paths):
    if any(path == item or path.startswith(item.rstrip("/") + "/") for item in excluded):
        return "excluded"
    if path in paths:
        return "scanned_findings"
    return "scanned_clear" if path in nodes else "unscanned"

def annotate(context, previous, current):
    name = context["repository"]
    old_nodes, old_excluded, old = indexed(previous)
    new_nodes, new_excluded, new = indexed(current)
    old_paths = {item["path"] for item in old.values()}
    new_paths = {item["path"] for item in new.values()}
    base_scope, head_scope = set(), set()
    by_base, by_head = {}, {}
    for entry in context["files"]:
        path = entry["path"]
        status = entry["status"]
        start_path = entry["previous_path"] if status == "renamed" else path
        if status not in {"added", "copied"}:
            base_scope.add(start_path)
            by_base[start_path] = entry
        if status != "removed":
            head_scope.add(path)
            by_head[path] = entry
        entry["baseline_status"] = ("absent" if status in {"added", "copied"}
                                    else file_state(start_path, old_nodes, old_excluded, old_paths))
        entry["head_status"] = ("absent" if status == "removed"
                                else file_state(path, new_nodes, new_excluded, new_paths))
        sha = context["merge_base"] if status == "removed" else context["head"]
        entry["url"] = source_url(name, sha, path)
        entry["snapshot"] = sha

    if not previous or not current:
        context["comparison"] = {"available": False, "reason": "Scan reports for the merge base and PR head are required."}
        return
    if any(previous[key] != current[key] for key in ("analyzer", "compiler", "advisory")):
        context["comparison"] = {"available": False, "reason": "The stored scan versions cannot be compared."}
        return
    comparable = not context["issues"] and previous["status"] == current["status"] == "complete"
    findings = {kind: [] for kind in ("new", "recurring", "resolved", "unverified")}
    old_scope = {key for key, finding in old.items() if finding["path"] in base_scope}
    new_scope = {key for key, finding in new.items() if finding["path"] in head_scope}

    def add(kind, finding, snapshot):
        findings[kind].append({"title": finding["title"], "path": finding["path"], "rule": finding["rule"],
            "snapshot": snapshot, "url": source_url(name, snapshot, finding["path"], finding["start"], finding["end"])})

    for key in sorted(new_scope):
        finding = new[key]
        entry = by_head[finding["path"]]
        if key in old:
            kind = "recurring"
        elif not context["issues"] and entry["status"] != "renamed" and (
                entry["baseline_status"] == "absent" or previous["status"] == "complete"
                and entry["baseline_status"] in {"scanned_clear", "scanned_findings"}):
            kind = "new"
        else:
            kind = "unverified"
        add(kind, finding, context["head"])
    for key in sorted(old_scope - new.keys()):
        finding = old[key]
        entry = by_base[finding["path"]]
        resolved = comparable and entry["status"] != "renamed" and (
            entry["head_status"] == "absent" or entry["head_status"] in {"scanned_findings", "scanned_clear"})
        add("resolved" if resolved else "unverified", finding, context["merge_base"])
    context["comparison"] = {"available": True, **findings}
