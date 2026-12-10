"""Start runs on AWS Batch and read their status (SCRUM3-31).

The New run page builds the job request with pipelines.build_run_config(); submit()
sends it to Batch. Jobs are only sent when the files live on S3 (S3_BUCKET is set):
with the local stand-in storage the run is recorded but not started, because a
Batch job cannot read files on this machine. BATCH_SUBMIT=0 turns sending off.

Settings (environment variables): AWS_REGION (default us-east-2) and BATCH_QUEUE
(read by build_run_config). AWS credentials come from the usual AWS places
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


def refresh_statuses(con, runs, client=None):
    """Update unfinished runs (dicts from db.list_runs) with their Batch status, in the list
    and in the database. Returns "" or a note to show when AWS could not be asked."""
    from web import db
    waiting = {r["job_id"]: r["run_id"] for r in runs if r.get("job_id") and r["status"] not in FINAL}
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
    return ""
