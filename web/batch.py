"""Start runs on AWS Batch and read their status (SCRUM3-31).

The New run page builds the job request with pipelines.build_run_config(); submit()
sends it to Batch. Jobs are only sent when the files live on S3 (S3_BUCKET is set):
with the local stand-in storage the run is recorded but not started, because a
Batch job cannot read files on this machine. BATCH_SUBMIT=0 turns sending off.

Settings (environment variables): AWS_REGION (default us-east-2) and BATCH_QUEUE
(read by build_run_config). PROJECT_DB: the project database (db/schema.sql); when it is
set, a run that reaches SUCCEEDED is loaded into it automatically. AWS credentials come from the usual AWS places
(aws configure, AWS_PROFILE, ...), never from this code.
"""
import os

# Batch job states; a run in one of FINAL never changes again.
FINAL = {"SUCCEEDED", "FAILED"}
# The fields of build_run_config()'s request that Batch's SubmitJob accepts.
SUBMIT_FIELDS = ("jobName", "jobQueue", "jobDefinition", "parameters", "containerOverrides", "tags")


def enabled(store):
    """True when runs started here should go to Batch."""
    return getattr(store, "backend", "") == "s3" and os.environ.get("BATCH_SUBMIT", "1") != "0"


def _client():
    import boto3
    return boto3.client("batch", region_name=os.environ.get("AWS_REGION", "us-east-2"))


def submit(config, client=None):
    """Submit one job request; returns the Batch job ID."""
    request = {k: config[k] for k in SUBMIT_FIELDS if config.get(k)}
    return (client or _client()).submit_job(**request)["jobId"]


def statuses(job_ids, client=None):
    """{job_id: (status, reason)} for the jobs Batch still knows (it forgets them after about 7 days)."""
    client = client or _client()
    ids = list(dict.fromkeys(j for j in job_ids if j))
    out = {}
    for i in range(0, len(ids), 100):  # DescribeJobs takes at most 100 IDs
        for job in client.describe_jobs(jobs=ids[i:i + 100])["jobs"]:
            out[job["jobId"]] = (job["status"], job.get("statusReason", ""))
    return out


def run_prefix(run):
    """Where a run's results are in storage: runs/<id>/outputs/; the variant-call job adds
    its Batch job ID (variant_calling/aws/batch_run.sh)."""
    prefix = f"runs/{run['run_id']}/outputs/"
    if run.get("pipeline") == "variant-call" and run.get("job_id"):
        prefix += f"{run['job_id']}/"
    return prefix


def load_finished(run, store=None):
    """Load a run that just reached SUCCEEDED into the project database (PROJECT_DB).
    Returns "" or a note to show; a failed load never changes the run's status."""
    db_path = os.environ.get("PROJECT_DB")
    if not db_path:
        return ""
    prefix = run_prefix(run)
    retry = f'Load it with: python -m db.load {db_path} "" {prefix} --from-storage'
    try:
        from db.load import load_from_storage
        from web.storage import get_storage
        message = load_from_storage(db_path, store or get_storage(), prefix)
        if message is None:
            return f"Run {run['run_id']} finished, but no result tables were found in {prefix}. {retry}"
        if "skipped" in message and "already in the database" not in message:
            return f"Run {run['run_id']} finished, but it was not loaded into the database ({message}). {retry}"
    except Exception as exc:
        return f"Run {run['run_id']} finished, but loading it into the database failed ({exc}). {retry}"
    return ""


def refresh_statuses(con, runs, client=None, store=None):
    """Update unfinished runs (dicts from db.list_runs) with their Batch status, in the list
    and in the database, and load runs that reach SUCCEEDED into the project database.
    Returns "" or a note to show (AWS could not be asked, or a load failed)."""
    from web import db
    waiting = {r["job_id"]: r["run_id"] for r in runs if r.get("job_id") and r["status"] not in FINAL}
    by_job = {r["job_id"]: r for r in runs if r.get("job_id") in waiting}
    if not waiting:
        return ""
    try:
        found = statuses(list(waiting), client)
    except Exception as exc:  # no credentials or no network: keep the last known status
        return f"Could not read the job status from AWS Batch ({exc}); showing the last known status."
    for job_id, (status, _reason) in found.items():
        db.set_status(con, waiting[job_id], status)
    for r in runs:
        if r.get("job_id") in found:
            r["status"] = found[r["job_id"]][0]
    notes = [load_finished(by_job[j], store) for j, (status, _) in found.items() if status == "SUCCEEDED"]
    return " ".join(n for n in notes if n)
