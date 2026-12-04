#!/usr/bin/env bash
set -euo pipefail

[[ $# -ge 3 ]] || {
    echo "Usage: write_manifest.sh <manifest> <samplesheet> <reference> [region]" >&2
    exit 64
}

OUT=$1
SHEET=$2
REFERENCE=$3
REGION=${4:-none}

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

if [[ -n "${GIT_SHA:-${GITHUB_SHA:-}}" ]]; then
    SHA=${GIT_SHA:-$GITHUB_SHA}
else
    SHA=$(git -C "$HERE" rev-parse HEAD 2>/dev/null || echo unknown)
fi

export OUT SHEET REFERENCE REGION SHA

python3 - <<'PY'
import csv
import hashlib
import json
import os
import pathlib
import datetime
import uuid
import subprocess

out = pathlib.Path(os.environ["OUT"])
sheet = pathlib.Path(os.environ["SHEET"])
reference = pathlib.Path(os.environ["REFERENCE"])
region = os.environ["REGION"]

now = datetime.datetime.now(datetime.timezone.utc).strftime(
    "%Y-%m-%dT%H:%M:%SZ"
)

with sheet.open(newline="") as handle:
    samples = [
        {
            "sample_id": row["sample_id"],
            "condition": row["condition"],
            "library_type": row["library_type"],
        }
        for row in csv.DictReader(handle)
    ]

def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()

def output_entry(filename, artifact_type):
    path = out.parent / filename
    return {
        "stage": "publish",
        "type": artifact_type,
        "path": filename,
        "checksum": checksum(path),
    }

batch_job = os.environ.get("AWS_BATCH_JOB_ID")

if batch_job:
    implementation = "aws-batch"
    platform_kind = "aws-batch"
elif os.environ.get("GITHUB_ACTIONS"):
    implementation = "docker"
    platform_kind = "docker-local"
else:
    implementation = "docker"
    platform_kind = "docker-local"

version = os.environ.get("PIPELINE_VERSION", "1.0.0")

vcf = out.parent / "cohort.filtered.vcf.gz"

result = subprocess.run(
    ["bcftools", "view", "-H", str(vcf)],
    capture_output=True,
    text=True,
    check=True,
)

variant_count = len(result.stdout.splitlines())

manifest = {
    "pipeline": {
        "name": "variant-call",
        "version": version,
        "implementation": implementation,
        "git_sha": os.environ["SHA"],
        "run_id": now + "-" + uuid.uuid4().hex[:8],
        "started_at": now,
        "finished_at": now,
        "exit_status": "success",
    },
    "platform": {
        "kind": platform_kind,
    },
    "reference": {
        "genome": reference.name,
    },
    "samples": samples,
    "outputs": [
        output_entry("cohort.filtered.vcf.gz", "cohort_vcf"),
        output_entry("variants.tsv", "variant_table"),
        output_entry("records-sha256.txt", "checksum"),
    ],
    "metrics": [
        {
            "metric": "n_variants_pass",
            "value": variant_count,
            "unit": "count",
            "stage": "publish",
            "sample_id": None,
        }
    ],
}

if batch_job:
    manifest["platform"]["batch_job_id"] = batch_job
    manifest["platform"]["region"] = os.environ.get(
        "AWS_REGION",
        os.environ.get("AWS_DEFAULT_REGION", "us-east-2")
    )

out.parent.mkdir(parents=True, exist_ok=True)
temporary = out.with_suffix(".json.tmp")
temporary.write_text(json.dumps(manifest, indent=2) + "\n")
temporary.replace(out)

print(f"Manifest written: {out}")
print(f"Samples: {len(samples)}")
print(f"Variants: {variant_count}")
PY
