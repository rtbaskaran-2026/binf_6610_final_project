# SCRUM3-44: Release both pipelines and validate the full-data run on AWS

Evidence for each acceptance criterion: what was released, from which commit, where it is in AWS, and
which Batch jobs prove it runs. Region **us-east-2**. No credentials, role ARNs or account IDs appear here;
image digests identify the exact images.

## Summary

| Acceptance criterion | Status | Evidence |
|---|---|---|
| Release chip-gr v1.1.0 through CI/CD | Done (plus fix release 1.1.1) | [1](#1-chip-gr-releases) |
| Release the variant-call pipeline through CI/CD | Done | [2](#2-variant-call-release) |
| Verify versioned ECR images and Batch job definitions | Done | [3](#3-ecr-images-and-batch-job-definitions) |
| Execute the full ChIP-seq dataset through the web platform | Done: run 6 | [4](#4-runs-started-from-the-web-platform) |
| Confirm SUCCEEDED status and required outputs in S3 | Done: run 6, 15 of 15 checks pass | [5](#5-full-data-run-outputs-and-validation) |
| Document deployment and execution evidence | This file | |

## How a release works

Pushing a version tag on a commit of `main` starts CD (GitHub Actions). CD refuses a tag whose commit is
not on `main`, logs in to AWS with OIDC (no stored keys), builds the image, checks the tool versions inside
it, pushes it to ECR tagged with the version, and registers a Batch job definition named after the version.

| Pipeline | Tag | Workflow | ECR image | Job definition |
|---|---|---|---|---|
| chip-gr | `vX.Y.Z` | `.github/workflows/cd.yml` | `chip-gr:X.Y.Z` | `chip-gr-X-Y-Z` |
| variant-call | `variant-call-vX.Y.Z` | `.github/workflows/cd-variant-call.yml` | `variant-call:X.Y.Z` | `variant-call-X-Y-Z` |

The chip-gr workflow only reacts to version tags (`v1.1.1`), never to `variant-call-v...` tags (#34).

## 1. chip-gr releases

| Version | Tag commit | What it adds | CD run | Image digest |
|---|---|---|---|---|
| 1.0.0 | `dad10e7` (#17) | all stages in one container (SCRUM3-26, 27, 39) | Sprint 1 | `sha256:30329189e64eabf819b37c6b111642e45c10cde2203ace6f8f789ac45943ff76` |
| 1.1.0 | `fba35f2` (#30) | the 4 December change: `--min-ips` (#26), CI at both thresholds (#30) | Actions run 48819387525, success | `sha256:5228a9daaafa95d8b9bf0ccf7b44cea0ddcd0d755bb954faf20b422d104fe324` |
| 1.1.1 | `1911144` (#36) | fix: bowtie2 index prefix when the index comes from a zip | Actions run 48868551573, success | `sha256:59a2ed4681771886d78f6043b1704fa274ac228264f82a8861a085ee67eaee75` |

Why 1.1.1: the first full run on 1.1.0 (run 5) failed at alignment. The pipeline took the first `*.1.bt2` file
of the unzipped GRCh38 index, and on the Fargate disk that was `GRCh38_noalt_as.rev.1.bt2`, so bowtie2 got the
prefix `GRCh38_noalt_as.rev`. CI had never used an index zip. #36 moves the lookup to `bin/index_prefix.sh`
(skips `.rev` files, refuses zero or two indexes), adds unit tests (`tests/test_index_prefix.py`; one of them
fails with the old lookup whatever the file order), and makes CI's second smoke run read a bowtie2 index zip.

## 2. variant-call release

| Version | Tag | Tag commit | CD run | Image digest |
|---|---|---|---|---|
| 1.0.0 | `variant-call-v1.0.0` | `1911144` (code from #23, CD from #34) | Actions run 48868586346, success | `sha256:7e6dcb4352e2f7d42b498940aa682607f0c4ddb522f1f24665e5118dffac5421` |

The image is `variant_calling/aws/Dockerfile`. CD checks its pinned tools before pushing
(`ci/verify_variant_call.sh`): bwa 0.7.19, samtools and bcftools 1.24, GATK 4.6.2.0, FastQC 0.12.1,
fastp 1.3.7, MultiQC 1.35, Nextflow 25.10.0, Snakemake 9.27.0, the AWS CLI and the pipeline files.
Job definition: Fargate, 2 vCPU, 8 GiB, 50 GiB disk; the job runs `batch_run.sh`, which copies `DATA` from S3,
runs the pipeline and copies the results to `RESULTS/<job id>/`.

Smoke data: `s3://chip-gr-shiksha-2026/variant-call/smoke/` (14 files, 30.1 MiB, from the variant-call
repository's `tests/smoke`): 3 samples (2 paired-end, 1 single-end), reference `smoke.fa` with `.fai`, `.dict`
and BWA index; contig `smoke_1mb` (GRCh38 chr19:20,000,000-21,000,000), `REGION=smoke_1mb`.

| Batch job | Job ID | Status | Outputs |
|---|---|---|---|
| variant-call 1.0.0, smoke | `b97d01d0-2459-4b40-b7fd-793af02ed265` | SUCCEEDED | `runs/variant-call/b97d01d0-.../`: `cohort.filtered.vcf.gz` (163 KiB) and `.tbi`, `manifest.json`, `multiqc_report.html` |

## 3. ECR images and Batch job definitions

Checked with the AWS CLI on 11 December. The digests of `chip-gr:1.1.0`, `chip-gr:1.1.1` and `variant-call:1.0.0`
in ECR match the ones their CD runs pushed (sections 1 and 2).

| ECR repository | Tags | Tag mutability |
|---|---|---|
| `chip-gr` | `1.0.0`, `1.1.0`, `1.1.1` | mutable |
| `variant-call` | `1.0.0` | immutable (a released version can never be overwritten) |

The untagged entries in `chip-gr` were pushed at the same moments as the tagged images: they are the build
attestations Docker's builder adds to each release, not old images.

| Job definition | Revision | Status | Platform | Settings (Batch parameters, default) |
|---|---|---|---|---|
| `chip-gr-1-0-0` | 1 | ACTIVE | Fargate, 4 vCPU, 16 GiB, 100 GiB | input, output, fasta, index_archive (public GRCh38), gtf, motifs, genome_size (`hs`), threads (4) |
| `chip-gr-1-1-0` | 1 | ACTIVE | same | as 1.0.0, plus `min_ips` (2) |
| `chip-gr-1-1-1` | 1 | ACTIVE | same | as 1.1.0 |
| `variant-call-1-0-0` | 1 | ACTIVE | Fargate, 2 vCPU, 8 GiB, 50 GiB | environment: DATA, RESULTS, REF_NAME, REGION, THREADS |

Batch verification of 1.1.0 and its new setting:

| Batch job | Job ID | Status | Result |
|---|---|---|---|
| chip-gr 1.1.0 smoke, `min_ips=3` | `7175e789-b942-4b6e-b767-35f3c4c40502` | SUCCEEDED | 56 consensus peaks (67 at the default), none called in fewer than 3 IPs; all stage outputs in `runs/smoke-1.1.0-minips3/` |

## 4. Runs started from the web platform

Started on the New run page (SCRUM3-31), which submits the job to the queue `chipgr-fargate-queue` with the
job definition's parameters and shows the Batch status on Run history. Outputs: `s3://chip-gr-shiksha-2026/runs/<run>/outputs/`.

| Run | Version | Data | Settings | Batch job ID | Status |
|---|---|---|---|---|---|
| 1 | 1.0.0 | smoke | smoke reference | `d97a19a0-c9ad-470b-bff1-7f42e9716487` | SUCCEEDED |
| 2 | 1.1.0 | smoke | smoke reference, min IPs 2 | `2fd547cb-6521-47bb-b883-a8bd2ad4e096` | SUCCEEDED |
| 3 | 1.1.0 | full samplesheet | **smoke reference by mistake** | `38e87aa0-823f-4420-93c8-d681af2176b9` | SUCCEEDED, not valid (see below) |
| 4 | 1.1.0 | smoke | min IPs 3 | `42f6a930-24df-405b-bd7d-0e1b38e76cec` | SUCCEEDED |
| 5 | 1.1.0 | full | full reference (GRCh38 index zip, `hs`) | `b3d0105a-02b2-430e-b89d-b1f4b041d33f` | FAILED at alignment: fixed in 1.1.1 |
| 6 | 1.1.1 | full | full reference, min IPs 2, 4 threads | `ee13ba76-e375-4a10-80d4-4349f9361a99` | **SUCCEEDED** in 2 h 54 min (log: `bowtie2 index prefix: /work/index/GRCh38_noalt_as`) |

Run 3 aligned the full reads to the 17 smoke windows only (`fasta=smoke/ref/region.fa.gz`, `genome_size=1700000`):
69 to 81 peaks per 15-minute IP and no gained site near the named genes. The New run form now refuses a
samplesheet that belongs to the other reference's folder (#36).

## 5. Full-data run: outputs and validation

Run 6 (chip-gr 1.1.1, Batch job `ee13ba76-e375-4a10-80d4-4349f9361a99`) started from the New run form with the
full samplesheet (`chip-gr-full/samplesheet.csv`, 12 samples), the full reference (public GRCh38 no-alt bowtie2
index, GRCh38 sequence, GENCODE 50, JASPAR 2026), `genome_size=hs`, min IPs 2 and 4 threads.

| | |
|---|---|
| Status | SUCCEEDED |
| Started / stopped | 11 December 2026, 20:33:59 / 23:28:15 UTC (15:33 / 18:28 ET) |
| Run time | 2 h 54 min on 4 vCPU (the request estimates about 3 hours) |
| Outputs | `s3://chip-gr-shiksha-2026/runs/6/outputs/` |

Note: run 6 shares its S3 folder. A smoke-data run also numbered 6 (chip-gr 1.1.0, min IPs 3) was started from Mollina's laptop and wrote to the same `runs/6/outputs/`. The full run finished later, and `run_config.json` shows `genome_size=hs` and `min_ips=2`.

The result tables were downloaded from that folder and checked with the team's full-run checker (SCRUM3-42,
`bin/validate_full_run.py`) against the research request's expectations. **15 of 15 checks pass:**

| Check | Result |
|---|---|
| Each 15-min IP has at least 1,000 peaks | PASS: 20,001, 11,997 and 8,552 |
| 0-min IPs have almost no peaks | PASS: 0, 0 and 0 |
| Most tested peaks gain GR | PASS: 11,683 consensus peaks tested, 11,679 gained, 0 lost |
| Replicates agree: PC1 separates 0 min from 15 min | PASS: PC1 -75.0, -48.2, -67.1 (0 min) vs 70.1, 66.0, 54.3 (15 min) |
| Gained site within 50 kb of FKBP5, TSC22D3, PER1, DUSP1, ZBTB16, KLF9, ERRFI1, SGK1, ANGPTL4 | PASS for all 9 (2 to 8 sites each; closest at 0 bp except KLF9 at 4,195 bp) |
| No gained site near GAPDH (control) | PASS |
| GR motif leads | PASS: AR first (same family), NR3C1 third of 105 motifs |

The checker read these outputs of the run, so they exist and are well formed: `peaks/<sample>_peaks.narrowPeak`
(6 IPs), `stats/de_results.tsv`, `stats/ip_scaling_pca.tsv` and `motifs/sea_results.tsv`. Reproduce with:

    aws s3 sync s3://chip-gr-shiksha-2026/runs/6/outputs/ run6/ --exclude "*" --include "*.tsv" \
      --include "*.narrowPeak" --include "*.bed" --include "*.png" --include "*.html"
    python bin/validate_full_run.py --outdir run6/validation --samplesheet <full samplesheet.csv> \
      --peaks-dir run6/peaks --de-results run6/stats/de_results.tsv --pca run6/stats/ip_scaling_pca.tsv \
      --gtf <gencode.v50.primary_assembly.basic.annotation.gtf.gz> --sea run6/motifs/sea_results.tsv

## Pull requests

#23 variant-call code, #26 `--min-ips`, #27 New run submits to Batch, #30 CI at both thresholds, #33 1.1.0 on
the form, #34 variant-call CD, #36 index prefix fix and 1.1.1, reference check.
