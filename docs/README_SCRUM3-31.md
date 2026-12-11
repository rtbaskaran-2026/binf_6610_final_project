# SCRUM3-31: Full dataset and compute resources on AWS

Region for every resource: **us-east-2** (the course policy blocks other regions).
No credentials, keys, role ARNs or account IDs appear in this repository.

## 1. Where the data lives in S3

Bucket: `chip-gr-shiksha-2026`

| S3 location | Contents |
|---|---|
| `chip-gr-full/samplesheet.csv` | the 12-sample samplesheet; `fastq_1` paths are relative (`fastq/SRR....fastq.gz`) |
| `chip-gr-full/fastq/` | the 12 gzipped FASTQ files (2.22 GB) |
| `chip-gr-full/ref/GCA_000001405.15_GRCh38_no_alt_analysis_set.fna.gz` | GRCh38 no-alt analysis set |
| `chip-gr-full/ref/gencode.v50.primary_assembly.basic.annotation.gtf.gz` | GENCODE 50 basic annotation |
| `chip-gr-full/ref/JASPAR2026_CORE_vertebrates_non-redundant_pfms_meme.txt` | JASPAR 2026 vertebrate motifs |
| `chip-gr-full/ref/MD5SUMS` | checksums of the reference files |
| `smoke/` | the smoke test set (samplesheet, `fastq/`, `ref/region.fa.gz`, `ref/region.gtf.gz`, `ref/motifs.meme`) |
| `runs/<run name>/` | results of each run |

17 objects, 3.0 GiB in total under `chip-gr-full/`. The original read-only data on Explorer was not changed.

## 2. Integrity check

The files were downloaded from Explorer, checked against the course `MANIFEST.md5` with an MD5 script, and
then uploaded with `aws s3 sync` (the AWS CLI checks every transfer):

    17 files checked: ALL MATCH

(12 FASTQ files, 4 reference files and `samplesheet.csv`.) On Explorer, `md5sum -c MANIFEST.md5` also reported OK for all 35 files of the original folder.

## 3. Bowtie2 index

The GRCh38 no-alt index is public: `s3://genome-idx/bt/GRCh38_noalt_as.zip` (3.5 GiB, in us-east-1).
Our AWS project refuses signed requests to us-east-1, so it is always read **without signing**:

    aws s3 cp --no-sign-request s3://genome-idx/bt/GRCh38_noalt_as.zip <destination>

`bin/run_pipeline.sh` does this automatically for the `genome-idx` bucket (parameter `index_archive`, default
`s3://genome-idx/bt/GRCh38_noalt_as.zip`); every other bucket is read with a signed request.
Access from a Fargate job in our project was tested with a Batch job that streamed the file: job 25cc6b53-63b7-44ea-8f70-7ed389d8f428 reached SUCCEEDED and streamed the whole file (3,749,245,718 bytes, 3.5 GiB).

## 4. Compute resources

| Item | Setting |
|---|---|
| Compute | AWS Batch on Fargate: compute environment `chipgr-fargate-ce`, queue `chipgr-fargate-queue` |
| Job definition | `chip-gr-<version with dashes>`, e.g. `chip-gr-1-0-0` |
| vCPU / memory | 4 vCPU, 16 GiB (bowtie2 needs about 3.3 GiB for the human index) |
| Working disk | 100 GiB ephemeral storage (the full run needs about 18 GB plus the index download) |
| Account limit | 12 Fargate On-Demand vCPUs, so 4 vCPU per job leaves room for 3 jobs at once |
| Environment cap | `maxvCpus` 8 on the compute environment, so 2 jobs of 4 vCPU run at once (raise it to 12 for 3); nothing runs, and nothing is billed, when no job is submitted |

Expected duration of a full run: about 3 hours on 2 cores according to the research request.

## 5. Full-data run (for SCRUM3-44)

    aws batch submit-job --region us-east-2 --job-name chip-gr-full --job-queue chipgr-fargate-queue --job-definition chip-gr-1-0-0 \
      --parameters input=s3://chip-gr-shiksha-2026/chip-gr-full,output=s3://chip-gr-shiksha-2026/runs/full-1,\
    fasta=s3://chip-gr-shiksha-2026/chip-gr-full/ref/GCA_000001405.15_GRCh38_no_alt_analysis_set.fna.gz,\
    gtf=s3://chip-gr-shiksha-2026/chip-gr-full/ref/gencode.v50.primary_assembly.basic.annotation.gtf.gz,\
    motifs=s3://chip-gr-shiksha-2026/chip-gr-full/ref/JASPAR2026_CORE_vertebrates_non-redundant_pfms_meme.txt,\
    genome_size=hs,threads=4

`index_archive` keeps its default (the public index), so the index is not rebuilt. `fasta` is still needed: the
pipeline uses it for the pooled-peak summit sequences that SEA reads. If `fasta`, `gtf` or `motifs` is left at
`none`, the nearest-gene, pooled-peak and motif stages are skipped with a warning.

Disk use, all inside the 100 GiB: the input prefix (3.0 GiB, `ref/` included), the unzipped index (about 3.75 GB;
the downloaded zip is deleted after unpacking), the uncompressed genome (about 3.1 GB), the SAM files of all
12 samples before filtering removes them, and the results.

## 6. Access

The job role `chipgr-batch-job-role` can read and write only this bucket. GitHub Actions logs in with OIDC
(no stored keys). Anyone who deploys the platform needs their own AWS project and must create these resources there.
