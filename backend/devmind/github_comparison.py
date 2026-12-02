from .github_binding import GITHUB_PROFILE as PROFILE, GITHUB_WORKSPACE as WORKSPACE

def baseline_rows(conn, repo, current, sha=None):
    if not current or not current["report"]:
        return []
    return conn.exec_driver_sql("""
        SELECT j.expected_snapshot AS sha,j.finished_at,
               CASE WHEN CAST(%(sha)s AS text) IS NOT NULL THEN r.report END AS report
        FROM devmind.jobs j
        JOIN devmind.scan_results r
            ON (r.workspace_id,r.repository,r.job_id)=(j.workspace_id,j.repository,j.id)
        WHERE j.workspace_id=%(workspace)s AND j.repository=%(repo)s AND j.access_epoch=%(epoch)s
          AND j.profile=%(profile)s AND j.advisory_revision=%(advisory)s AND j.analysis_revision=%(analysis)s
          AND j.branch=%(branch)s AND j.expected_snapshot<>%(current)s
          AND (CAST(%(sha)s AS text) IS NULL OR j.expected_snapshot=%(sha)s)
        ORDER BY j.finished_at DESC NULLS LAST,j.id DESC LIMIT 10
    """, {"workspace": WORKSPACE,"repo": repo["name"],"epoch": repo["access_epoch"],"profile": PROFILE,
          "branch": current["branch"],"advisory": current["advisory_revision"],"analysis": current["analysis_revision"],"current": current["expected_snapshot"],"sha": sha}).mappings().all()

def deltas(previous, current):
    if any(previous[key] != current[key] for key in ("analyzer", "compiler", "advisory")):
        return {"available": False, "reason": "The analyzer or advisory versions differ from the baseline."}
    old = {item["fingerprint"]: item for item in previous["findings"]}
    new = {item["fingerprint"]: item for item in current["findings"]}
    missing = [{"title": old[key]["title"], "path": old[key]["path"]} for key in sorted(old.keys() - new.keys())]
    can_resolve = previous["status"] == current["status"] == "complete"
    return {
        "available": True, "baseline": previous["snapshot"], "current": current["snapshot"],
        "new": len(new.keys() - old.keys()), "recurring": len(new.keys() & old.keys()),
        "resolved": missing if can_resolve else [], "unverified": [] if can_resolve else missing,
    }
