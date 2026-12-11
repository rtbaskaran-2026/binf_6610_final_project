# SCRUM3-27: CI/CD and release of chip-gr

## Files
- `bin/run_pipeline.sh`: runs all 13 stages in one command (laptop, CI and Batch)
- `.github/workflows/ci.yml`: on every push and pull request: build, verify, unit tests, smoke run
- `.github/workflows/cd.yml`: on a tag `vX.Y.Z`: build, verify, push to ECR, register a Batch job definition
- `batch/jobdef.template.json`: the job definition; its `parameters` are the settings and defaults the New run form shows

## Stages
All stages are wired in and CI runs them with `--strict`: see `docs/README_SCRUM3-39.md` for the stage
list, options and output layout.

## Run it
    bash bin/run_pipeline.sh --input DIR --output DIR --fasta ref.fa.gz --gtf ann.gtf.gz --motifs motifs.meme --genome-size 1700000   # smoke
    bash bin/run_pipeline.sh --input s3://B/full --output s3://B/runs/full --index-archive s3://genome-idx/bt/GRCh38_noalt_as.zip --fasta s3://B/full/ref/genome.fa.gz --gtf s3://B/full/ref/gencode.gtf.gz --motifs s3://B/full/ref/motifs.meme   # full

`--dry-run` prints every command without running it. The public index bucket is read without signing
(our AWS project refuses signed requests to us-east-1); every other bucket is signed.

## What CI tests
On every push and pull request (check `smoke`): the unit tests, a build of the image, the tool versions,
and the smoke set run twice inside the container with `--strict`, once at the default consensus
threshold (2 IPs) and once with `--min-ips 3` (SCRUM3-67). After each run, `ci/check_smoke_outputs.sh`
checks that every stage wrote its outputs; `ci/check_min_ips.sh` then checks that every consensus peak
meets its threshold and that the `--min-ips 3` run keeps exactly the default run's peaks called in at
least 3 IPs. Values outside 1 to 6 must be refused. Both runs' outputs are kept as the `smoke-output`
artifact of the run.

## AWS resources (us-east-2)
| What | Name |
|---|---|
| S3 bucket | `chip-gr-shiksha-2026` (`smoke/`, `chip-gr-full/`, `runs/`; see `docs/README_SCRUM3-31.md`) |
| ECR repository | `chip-gr` (image tag = version, e.g. `chip-gr:1.0.0`) |
| Batch compute environment | `chipgr-fargate-ce` (Fargate, max 8 vCPU, nothing runs or is billed when idle) |
| Batch job queue | `chipgr-fargate-queue` |
| Job definition | `chip-gr-<version with dashes>`, e.g. `chip-gr-1-0-0` |
| Job role | `chipgr-batch-job-role` (read/write the bucket only) |
| Execution role | `chipgr-batch-exec-role` (pull the image, write logs) |
| GitHub role | `chipgr-github-oidc` (OIDC, only for `v*` tags of this repo; push `chip-gr` images, register `chip-gr-*` job definitions) |

Each job gets 4 vCPU, 16 GiB memory and 100 GiB disk (see `docs/README_SCRUM3-31.md` for the full run's needs). The job uses a public IP to reach ECR and S3, so no NAT gateway
is needed. Override any setting at submit time with `--parameters`.

## Release
    git checkout main && git pull
    git tag v1.0.0 && git push origin v1.0.0
CD only releases a tag whose commit is on `main`. GitHub logs in to AWS with OIDC, so there are no AWS
keys. It needs these repository secrets: `AWS_ROLE_ARN`, `AWS_REGION`, `BATCH_JOB_ROLE_ARN` and
`BATCH_EXECUTION_ROLE_ARN`. They contain the account ID, so they go only in GitHub Secrets, never in the repo.

## Submit the smoke job on Batch
v1.0.0 was released this way and its smoke job SUCCEEDED (job `9d77aafd-7114-42c6-ad36-ebcd61e8d70a`).

    aws s3 sync tests/smoke s3://chip-gr-shiksha-2026/smoke
    aws batch submit-job --region us-east-2 --job-name chip-gr-smoke \
      --job-queue chipgr-fargate-queue --job-definition chip-gr-1-0-0 \
      --parameters input=s3://chip-gr-shiksha-2026/smoke,output=s3://chip-gr-shiksha-2026/runs/smoke,fasta=s3://chip-gr-shiksha-2026/smoke/ref/region.fa.gz,index_archive=none,gtf=s3://chip-gr-shiksha-2026/smoke/ref/region.gtf.gz,motifs=s3://chip-gr-shiksha-2026/smoke/ref/motifs.meme,genome_size=1700000,threads=4
A job whose results fail to upload to S3 is reported as failed.
