# BINF6610 Final Project - Group 3

Scientific Computing (BINF6610), Final Project.

## What this project is
A small computing platform for a research group studying the glucocorticoid receptor (GR). It runs two pipelines on AWS Batch from a web page:

- **chip-gr** (new): a ChIP-seq pipeline that finds where GR binds the genome 15 minutes after dexamethasone compared with no hormone, which genes lie near the sites that gain GR, and which DNA motif marks the strongest sites.
- **variant-call**: the variant-calling pipeline from the course assignments.

A scientist chooses a pipeline and data on the New run form, starts a run on AWS Batch, and reads the answers on a results page.

## Repository layout
- `bin/`: chip-gr pipeline scripts (`bin/run_pipeline.sh` runs every stage)
- `variant_calling/`: the variant-call pipeline (Nextflow and Snakemake) and its Dockerfile
- `Dockerfile`, `environment.yml`: the chip-gr image
- `batch/`: AWS Batch job definition templates
- `ci/`: checks used by CI and CD, and the release-record writer
- `.github/workflows/`: CI (`ci.yml`) and releases (`cd.yml`, `cd-variant-call.yml`)
- `db/`: the project database: schema (`schema.sql`), loader (`load.py`) and queries (`queries/`)
- `web/`: the Dash web app (New run, Run history, Results, S3 files); see `web/README.md`
- `schemas/`: expected columns of the output tables
- `tests/`: automated tests and the smoke dataset (`tests/smoke/`)
- `docs/`: one README per task (e.g. README_SCRUM3-14.md)

## Build and test
Python 3.12 (the version CI uses) and Docker are needed.

```bash
pip install -r web/requirements.txt
PYTHONPATH=. python -m unittest discover -s tests -v   # unit tests (no AWS needed)
docker build -t chip-gr .                              # the chip-gr image
docker run --rm chip-gr bash /app/ci/verify_container.sh
```

Run the pipeline on the smoke dataset, as CI does:

```bash
mkdir -p out && chmod 777 out
docker run --rm -v "$PWD/tests/smoke:/data:ro" -v "$PWD/out:/out" chip-gr \
  bash /app/bin/run_pipeline.sh --input /data --output /out --workdir /tmp/work \
  --fasta /data/ref/region.fa.gz --gtf /data/ref/region.gtf.gz --motifs /data/ref/motifs.meme \
  --genome-size 1700000 --threads 2 --strict
bash ci/check_smoke_outputs.sh out tests/smoke/samplesheet.csv
```

Run the web app locally (http://127.0.0.1:8050). Without `S3_BUCKET` it uses local storage and does not submit to AWS:

```bash
python -m web.app
```

Load a run into the project database by hand (see `db/README.md`):

```bash
S3_BUCKET=<bucket> AWS_REGION=<region> python -m db.load chip_gr.db "" runs/<id>/outputs/ --from-storage
```

With `PROJECT_DB` set to the database file, the web app loads each run into it automatically when the run succeeds (SCRUM3-73), and Run history and the ChIP-seq Results page read loaded runs from it.

CI (`.github/workflows/ci.yml`) runs on every push and pull request. It runs the unit tests, builds the image, checks the tools, and runs the smoke dataset twice (default threshold and `--min-ips 3`).

## Release
Releases run from a version tag on a commit that is already on `main`.

```bash
git switch main && git pull
git tag v1.2.0 && git push origin v1.2.0                   # chip-gr (cd.yml)
git tag variant-call-v1.1.0 && git push origin variant-call-v1.1.0   # variant-call (cd-variant-call.yml)
```

CD then:
- builds and checks the image;
- pushes it to ECR as `chip-gr:<version>` or `variant-call:<version>`;
- registers the AWS Batch job definition (e.g. `chip-gr-1-2-0`);
- writes a release record to `s3://<bucket>/releases/<pipeline>/<version>.json`.

GitHub logs in to AWS with OIDC, so no AWS keys are stored. To make the new version selectable on the New run form, add it to `web/pipelines.py` and `db/seed.sql`.

## Team
- Dianah Kasemire
- Asmitha Nagajothi Purushotam
- Fardina Tabassum
- Mollina Kaul
- Shiksha Nayak
- Aarthee Baskaran
