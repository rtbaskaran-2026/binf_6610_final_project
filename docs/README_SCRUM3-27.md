# SCRUM3-27: CI/CD and release of chip-gr

## Files
- `bin/run_pipeline.sh`: runs all 13 stages in one command (laptop, CI and Batch)
- `.github/workflows/ci.yml`: on every push and pull request: build, verify, unit tests, smoke run
- `.github/workflows/cd.yml`: on a tag `vX.Y.Z`: build, verify, push to ECR, register a Batch job definition
- `batch/jobdef.template.json`: the job definition; its `parameters` are the settings and defaults the New run form shows

## Stages from other tickets
Already wired in: stage 5 `coverage_tracks.py` (SCRUM3-20, writes `coverage/*.bw`) and stage 9
`nearest_gene.py` (SCRUM3-18, writes `annotation/nearest_genes.tsv` and
`annotation/de_results_annotated.tsv`; runs after PyDESeq2 and is skipped if no `--gtf` is given).

Still to come (SCRUM3-39, next PR): `average_signal.py`, `pooled_peak_calling.py` + `sea_motif_enrichment.py`
and MultiQC. Until then `run_pipeline.sh` skips these stages with a warning. Once they are wired in, CI
runs with `--strict` so a skipped stage fails the build. Each is called as
`<script> <outdir> <samplesheet> <gtf> <threads>` and reads/writes the standard layout:

| Stage | Script | Reads | Writes |
|---|---|---|---|
| 11 signal | `signal_profile.sh` | `coverage/`, `stats/de_results.tsv` | `signal/` |
| 12 motifs | `find_motifs.sh` | `peaks/`, `stats/`, GTF, reference | `motifs/` |
| 13 MultiQC | `run_multiqc.sh` | everything in `<outdir>` | `multiqc/` |

Output layout: `preprocessing/ alignment/ filtered/ peaks/ consensus/ stats/` plus the folders above.

## Run it
    bash bin/run_pipeline.sh --input DIR --output DIR --fasta ref.fa --gtf ann.gtf --genome-size 1700000   # smoke
    bash bin/run_pipeline.sh --input s3://B/in --output s3://B/out --index-archive s3://genome-idx/bt/GRCh38_noalt_as.zip --gtf s3://B/ref/gencode.gtf.gz   # full

`--dry-run` prints every command without running it. The public index bucket is read without signing
(our AWS project refuses signed requests to us-east-1); every other bucket is signed.

## AWS resources (us-east-2)
| What | Name |
|---|---|
| S3 bucket | `binf6610-chipgr-sn` (`smoke/`, `full/`, `runs/`) |
| ECR repository | `chip-gr` (image tag = version, e.g. `chip-gr:1.0.0`) |
| Batch compute environment | `chip-gr-fargate` (Fargate, scales to 0 when idle) |
| Batch job queue | `binf6610-batch-queue` |
| Job definition | `chip-gr-<version with dashes>`, e.g. `chip-gr-1-0-0` |
| Job role | `chip-gr-batch-job-role` (read/write the bucket only) |
| Execution role | `ecsTaskExecutionRole` (pull the image, write logs) |
| GitHub role | `github-actions-chip-gr` (OIDC; push `chip-gr` images, register `chip-gr-*` job definitions) |

Each job gets 4 vCPU, 16 GiB memory and 100 GiB disk (the full run needs about 26 GB: FASTQs,
BAMs, the 3.75 GB index and its zip). The job uses a public IP to reach ECR and S3, so no NAT gateway
is needed. Override any setting at submit time with `--parameters`.

## Release
    git checkout main && git pull
    git tag v1.0.0 && git push origin v1.0.0
CD only releases a tag whose commit is on `main`. GitHub logs in to AWS with OIDC, so there are no AWS
keys. It needs these repository secrets: `AWS_ROLE_ARN`, `AWS_REGION`, `BATCH_JOB_ROLE_ARN` and
`BATCH_EXECUTION_ROLE_ARN`. They contain the account ID, so they go only in GitHub Secrets, never in the repo.

## Submit the smoke job on Batch
    aws s3 sync tests/smoke s3://binf6610-chipgr-sn/smoke
    aws batch submit-job --region us-east-2 --job-name chip-gr-smoke \
      --job-queue binf6610-batch-queue --job-definition chip-gr-1-0-0 \
      --parameters input=s3://binf6610-chipgr-sn/smoke,output=s3://binf6610-chipgr-sn/runs/smoke,fasta=s3://binf6610-chipgr-sn/smoke/ref/region.fa.gz,index_archive=none,gtf=s3://binf6610-chipgr-sn/smoke/ref/region.gtf.gz,genome_size=1700000,threads=4
A job whose results fail to upload to S3 is reported as failed.
