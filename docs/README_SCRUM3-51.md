# SCRUM3-51: Release records in S3 (the team's better-to-have feature)

Chosen at the Sprint 1 Scrum meeting on 4 December: for every release, keep an **immutable record** in S3
of what was released — version, git tag and commit, image digest and Batch job definition revision — so
anyone can tell exactly which code and which image a run used.

## Where the records are

    s3://chip-gr-shiksha-2026/releases/<pipeline>/<version>.json

for example `releases/chip-gr/1.1.1.json`:

```json
{
  "pipeline": "chip-gr",
  "version": "1.1.1",
  "git": {"tag": "v1.1.1", "commit": "191114466adc304bc171b46b7cd845f284d6ab43"},
  "image": {"repository": "chip-gr", "tag": "1.1.1",
            "digest": "sha256:59a2ed4681771886d78f6043b1704fa274ac228264f82a8861a085ee67eaee75"},
  "job_definition": {"name": "chip-gr-1-1-1", "revision": 1},
  "released_at": "2026-12-11T20:30:03Z",
  "ci_run": "https://github.com/rtbaskaran-2026/binf_6610_final_project/actions/runs/48868551573"
}
```

The record holds the repository name and digest, never the full image address, which would contain the AWS
account ID. The digest identifies the image exactly: `aws ecr describe-images --repository-name chip-gr
--image-ids imageDigest=<digest>` finds it.

## How a record is written

- **On every release, by CD.** After pushing the image and registering the job definition, both
  `.github/workflows/cd.yml` and `cd-variant-call.yml` run `ci/write_release_record.py` with the tag, commit,
  pushed image digest and the revision Batch returned.
- **Immutable.** The record is written with S3's conditional write (`If-None-Match: *`): if a record for that
  pipeline and version exists, S3 refuses the write and the CD run fails with *"a release record is never
  overwritten. Release a new version instead."* A version's record can therefore never change.
- **Earlier releases.** chip-gr 1.0.0, 1.1.0, 1.1.1 and variant-call 1.0.0 were released before CD wrote
  records. `ci/backfill_release_records.sh` writes theirs once, from the values of their CD runs (checked in ECR
  and Batch, see `docs/README_SCRUM3-44.md`); it is also refused if a record exists.

The GitHub role (`chipgr-github-oidc`, policy `chipgr-cd`) may write only to `releases/*` in the bucket:

```json
{ "Effect": "Allow", "Action": "s3:PutObject",
  "Resource": "arn:aws:s3:::chip-gr-shiksha-2026/releases/*" }
```

## Where the records are shown

- **New run:** under the chosen version — release tag and commit, image and digest, job definition and
  revision, release time — so the user sees exactly what will run before starting it.
- **Results:** in each run's header (chip-gr and variant-call), the record of the run's version.

Without a record (or without AWS access) the pages say so and keep working (`web/releases.py`).

## Tests

`tests/test_release_records.py`: the record's fields; that no account ID or registry address can get into a
record; malformed versions, digests, commits and image tags are refused; CD and the pages use the same key;
the write uses `--if-none-match *`, an existing record is never replaced and other errors are reported (with a
stand-in `aws` command); the pages read a record from storage and show nothing for a missing or broken one.

## Check it

    aws s3 ls s3://chip-gr-shiksha-2026/releases/ --recursive
    aws s3 cp s3://chip-gr-shiksha-2026/releases/chip-gr/1.1.1.json -
    # writing the same record again must be refused:
    bash ci/backfill_release_records.sh

# Variant-call results from the project SQLite (SCRUM3-51)

The Assignment 10 results page (`web/variant_call.py`, shown at `/results?vrun=<run id>`) now reads the
project database as well as the Assignment 10 one: set `VARIANT_DB` to a database built from `db/schema.sql`.

- **Loading a run.** `db.load` reads the AWS Batch variant-call output (`manifest.json`,
  `cohort.filtered.vcf.gz`, `multiqc_report.html`): the VCF's records go into `variants` (a missing QUAL is
  NULL; FILTER is kept as written), and because this manifest has no `params`, its settings go into
  `run_params`: reference, genomic region (`genomic_region`), implementation, commit, Batch job and queue, tool versions (`tool:<name>`)
  and any QC metrics (`qc:<sample>:<metric>`). `--from-storage` also downloads the run's VCF.
- **The page.** Header: run, pipeline, version, implementation, date and the version's release record.
  *Settings and QC*: the settings, the QC metrics (or "none recorded"), the MultiQC report and the number of
  output files recorded with their SHA-256. Then the Assignment 10 samples, site plots (filter, type, Ts/Tv,
  quality) and site table.

Load the variant-call release's smoke run on AWS and open it:

    sqlite3 project.db < db/schema.sql && sqlite3 project.db < db/seed.sql
    S3_BUCKET=chip-gr-shiksha-2026 AWS_REGION=us-east-2 PYTHONPATH=. \
      python -m db.load project.db "" runs/variant-call/b97d01d0-2459-4b40-b7fd-793af02ed265/ --from-storage
    VARIANT_DB=project.db S3_BUCKET=chip-gr-shiksha-2026 AWS_REGION=us-east-2 python -m web.app

Tests: `tests/test_variant_call_results.py` loads a folder laid out like the Batch output (locally and through
`--from-storage`), checks the sites (SNP, indel, multiallelic, missing QUAL), settings, QC metrics, outputs and
samples the page reads, that loading twice is skipped, and that the Assignment 10 database still works.
