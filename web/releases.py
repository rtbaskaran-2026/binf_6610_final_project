"""Release records (SCRUM3-51, the team's better-to-have feature).

CD writes one immutable record per released version to releases/<pipeline>/<version>.json in
the bucket (ci/write_release_record.py): the git tag and commit, the image repository, tag and
digest, and the Batch job definition name and revision. The pages show it next to a version,
so anyone can see exactly what code and which image a run used.
"""
import json

from web.storage import get_storage


def record_key(pipeline, version):
    return f"releases/{pipeline}/{version}.json"


def get_record(pipeline, version, store=None):
    """The release record of one version, or None (no record, no access, or unreadable)."""
    if not pipeline or not version:
        return None
    try:
        data = (store or get_storage()).download(record_key(pipeline, version))
        record = json.loads(data)
    except Exception:  # missing key, no AWS access, not JSON: show "no record" rather than fail
        return None
    return record if isinstance(record, dict) else None


def summary(record):
    """Label/value pairs for a page, from a record (missing parts are left out)."""
    if not record:
        return []
    git = record.get("git") or {}
    image = record.get("image") or {}
    job = record.get("job_definition") or {}
    rows = []
    if git.get("tag") or git.get("commit"):
        rows.append(("Release", f"{git.get('tag', '')} at commit {str(git.get('commit', ''))[:7]}".strip()))
    if image.get("digest"):
        rows.append(("Image", f"{image.get('repository', '')}:{image.get('tag', '')} "
                              f"({str(image['digest'])[:19]}…)"))
    if job.get("name"):
        rows.append(("Job definition", f"{job['name']} revision {job.get('revision', '?')}"))
    if record.get("released_at"):
        rows.append(("Released", str(record["released_at"]).replace("T", " ").replace("Z", " UTC")))
    return rows
