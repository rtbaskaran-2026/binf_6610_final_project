# variant-call 1.0.0

Germline variant calling: FastQC, fastp, BWA-MEM, MarkDuplicates, HaplotypeCaller, joint
genotyping, filtering, MultiQC and a run manifest. Run it with Bash, Nextflow or Snakemake.

## Inputs
- Samplesheet CSV: `sample_id, library_type, r1_fastq, r2_fastq` (`paired` or `single`).
  FASTQ paths are relative to the samplesheet, or full `s3://` paths.
- Reference FASTA with its `.fai`, BWA index and `.dict`, and a region to call in.

## Run it
```bash
REF=ref/smoke.fa bash run_pipeline.sh samplesheet.csv out/                      # Bash
nextflow run main.nf -profile docker --samplesheet samplesheet.csv --ref ref/smoke.fa --region chr20:1-1000000
snakemake --profile profiles/laptop --config samplesheet=samplesheet.csv ref=ref/smoke.fa region=chr20:1-1000000
S3_BUCKET=<bucket> AWS_REGION=<region> AWS_ACCOUNT_ID=<account> nextflow run main.nf -profile awsbatch ...
```

## AWS Batch image
`docker build -f aws/Dockerfile -t variant-call:1.0.0 .` from `variant_calling/`.
`aws/job-definition.json` is the job definition; fill in `<image>`, `<bucket>`, `<account>`,
`<version>` and `<commit>` when registering it.

## Outputs
`results/`: the filtered cohort VCF, QC, the MultiQC report and `manifest.json`.
