# Web platform (SCRUM3-35 to 38)

A Dash app with four pages, driven by the pipeline registry in `pipelines.py`:

| Page | Story | What it does |
|---|---|---|
| Overview, pipeline picker | SCRUM3-35 | Choose ChIP-seq or variant calling; every page follows the choice |
| New run | SCRUM3-37, SCRUM3-31 | Pipeline, released version (from the database), S3 samplesheet and version settings; checks the samplesheet and the settings, writes the AWS Batch job request to `runs/<id>/run_config.json` and, with S3 storage, submits the job to AWS Batch |
| Run history | SCRUM3-35, SCRUM3-31 | Runs started here with their AWS Batch job and status (refreshed from Batch on each visit), plus the variant-call runs from `VARIANT_DB` (the Assignment 10 or project database) |
| Results | SCRUM3-38 | Run ID, version and settings, then one section per question in the request; variant-call runs use the Assignment 10 results page (`web/variant_call.py`) |
| S3 files | SCRUM3-36 | List (with full S3 paths), upload, download and delete files on S3, or a local folder without AWS |

## Run it
From the repository root:
```bash
pip install -r web/requirements.txt
python -m web.make_demo_results --outdir demo_results   # fake tables to try the Results page
python -m web.make_demo_variant_db                      # mock variant-call records (Assignment 10 schema)
python -m web.app                                       # open http://127.0.0.1:8050
python -m unittest discover -s tests -v
```

## Settings (environment variables)
- `WEB_DB`: SQLite file for run records (default `web_platform.sqlite`)
- `VARIANT_DB`: the variant-call database, either the Assignment 10 database or the project database (default `variant_runs.sqlite`)
- `PROJECT_DB`: if set, runs that succeed are loaded into this project database automatically (SCRUM3-73), and Run history and the ChIP-seq Results page read loaded runs from it: QC, peaks per IP, PCA, motifs, settings and peak count (item 5). Runs not loaded yet are read from their files.
- `S3_BUCKET`, `S3_PREFIX`, `AWS_REGION`: use S3 on the Files page; without `S3_BUCKET` it uses `LOCAL_STORAGE_DIR` (default `web_storage/`)
- `BATCH_QUEUE`: the AWS Batch job queue (default `chipgr-fargate-queue`); `BATCH_SUBMIT=0` records runs without sending them

## Start runs on AWS Batch (SCRUM3-31)
With `S3_BUCKET` set, Start run submits the job to AWS Batch. AWS credentials come from the usual places
(`aws configure`, `AWS_PROFILE`), never from the code; they need `batch:SubmitJob`, `batch:TagResource` and
`batch:DescribeJobs`, and read/write on the bucket. From the repository root:
```bash
export S3_BUCKET=chip-gr-shiksha-2026 AWS_REGION=us-east-2
python -m web.app
```
On New run choose `smoke/samplesheet.csv` with reference `smoke` (or `chip-gr-full/samplesheet.csv` with `full`).
The form sends the job definition's parameters (`input`, `output`, `fasta`, `index_archive`, `gtf`, `motifs`,
`genome_size`, `threads`; `min_ips` from 1.1.0), never a command. The samplesheet must be called
`samplesheet.csv` and sit in a folder with its `fastq/` folder; results go to `runs/<run id>/outputs/`.
The smoke reference builds its bowtie2 index from `smoke/ref/region.fa.gz`; the full one downloads the public
GRCh38 index.

## Adding a pipeline
Add an entry to `PIPELINES` in `pipelines.py`: its form fields and its results sections
(kinds: qc, peaks, volcano, pca, image, genes, motifs, files). No page code changes.

## What the Results page expects
It finds each table by file name anywhere under the results folder:
`alignment_stats.tsv` (SCRUM3-9), `peak_counts.tsv` (SCRUM3-12), `de_results_annotated.tsv` (SCRUM3-14 + SCRUM3-18), `ip_scaling_pca.tsv` and
`pca_variance.tsv` (SCRUM3-17), `gained_profile.png` (SCRUM3-19), `motifs.tsv` (SCRUM3-22),
`multiqc_report.html` (SCRUM3-25). A missing table shows "Not in this run yet".

## Open points for the team
- `db.py` holds placeholder tables until the SQLite schema (SCRUM3-32/33) is merged.
- Confirm the column and file names above with SCRUM3-18, 19 and 22.
