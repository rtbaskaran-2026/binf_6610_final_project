#!/usr/bin/env python3
"""Write the immutable release record of one pipeline version to S3 (SCRUM3-51).

    python ci/write_release_record.py --bucket B --pipeline chip-gr --version 1.1.1 --tag v1.1.1 \
        --commit <sha> --image <registry>/chip-gr:1.1.1 --digest sha256:... \
        --job-definition chip-gr-1-1-1 --revision 1 [--ci-run URL] [--released-at ISO] [--dry-run]

The record goes to s3://<bucket>/releases/<pipeline>/<version>.json. It is written with
"If-None-Match: *", so S3 refuses to overwrite a record that exists: a released version's
record can never change. The record holds the repository name and digest, never the full
image address, which would contain the AWS account ID.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


def record_key(pipeline, version):
    return f"releases/{pipeline}/{version}.json"


def build_record(pipeline, version, tag, commit, image, digest, job_definition, revision,
                 released_at, ci_run=None):
    """The release record as a dict. Raises ValueError on a malformed field."""
    if not VERSION.match(version):
        raise ValueError(f"version must look like 1.2.3, not {version!r}")
    if not DIGEST.match(digest):
        raise ValueError(f"digest must look like sha256:<64 hex>, not {digest!r}")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError(f"commit must be a full 40-character git SHA, not {commit!r}")
    repository, _, image_tag = image.rsplit("/", 1)[-1].partition(":")
    if image_tag != version:
        raise ValueError(f"image tag {image_tag!r} does not match version {version!r}")
    return {
        "pipeline": pipeline,
        "version": version,
        "git": {"tag": tag, "commit": commit},
        "image": {"repository": repository, "tag": image_tag, "digest": digest},
        "job_definition": {"name": job_definition, "revision": int(revision)},
        "released_at": released_at,
        "ci_run": ci_run or "",
    }


def upload(bucket, key, record):
    """Put the record only if no record exists. Returns (ok, message)."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(record, f, indent=2)
        f.write("\n")
        body = f.name
    r = subprocess.run(["aws", "s3api", "put-object", "--bucket", bucket, "--key", key,
                        "--body", body, "--content-type", "application/json",
                        "--if-none-match", "*"], capture_output=True, text=True)
    if r.returncode == 0:
        return True, f"wrote s3://{bucket}/{key}"
    if "PreconditionFailed" in r.stderr or "ConditionalRequestConflict" in r.stderr:
        return False, (f"s3://{bucket}/{key} already exists: a release record is never overwritten. "
                       "Release a new version instead.")
    return False, f"could not write s3://{bucket}/{key}: {r.stderr.strip()}"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--bucket", required=True)
    p.add_argument("--pipeline", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--tag", required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--image", required=True, help="the pushed image, <registry>/<repository>:<version>")
    p.add_argument("--digest", required=True)
    p.add_argument("--job-definition", required=True)
    p.add_argument("--revision", required=True, type=int)
    p.add_argument("--ci-run", default="")
    p.add_argument("--released-at", default=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    p.add_argument("--dry-run", action="store_true", help="print the record, write nothing")
    a = p.parse_args(argv)
    try:
        record = build_record(a.pipeline, a.version, a.tag, a.commit, a.image, a.digest,
                              a.job_definition, a.revision, a.released_at, a.ci_run)
    except ValueError as exc:
        sys.exit(f"ERROR: {exc}")
    print(json.dumps(record, indent=2))
    if a.dry_run:
        return
    ok, message = upload(a.bucket, record_key(a.pipeline, a.version), record)
    print(message)
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
