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

Still to come: `run_pipeline.sh` skips a stage whose script is not in `bin/` and prints a warning.
Use `--strict` (and add it in `ci.yml`) once all three exist. Each is called as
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

## Release
    git checkout main && git pull
    git tag v1.0.0 && git push origin v1.0.0
CD only releases a tag whose commit is on `main`. It needs the repo secrets `AWS_ACCESS_KEY_ID`,
`AWS_SECRET_ACCESS_KEY`, `AWS_REGION` and `BATCH_JOB_ROLE_ARN`. Never put these in the repo.

## Submit the smoke job on Batch
    aws batch submit-job --job-name chip-gr-smoke --job-queue QUEUE --job-definition chip-gr-1-0-0 \
      --parameters input=s3://BUCKET/smoke,output=s3://BUCKET/runs/smoke,fasta=s3://BUCKET/smoke/reference.fa,index_archive=none,gtf=s3://BUCKET/smoke/annotation.gtf,genome_size=1700000
