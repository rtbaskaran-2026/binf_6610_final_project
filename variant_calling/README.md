# Assignment 6 — AWS Batch

This branch contains two implementations of the variant-calling pipeline on AWS Batch.

## Part A — Bash pipeline

- Container definition: `aws/Dockerfile`
- AWS Batch entry script: `aws/batch_run.sh`
- Container image details: `IMAGE.md`
- Successful run outputs: `aws-run/`
- Variant-record checksum: `aws-run/records-sha256.txt`

## Part B — Nextflow pipeline

- Workflow: `main.nf`
- AWS Batch configuration: `nextflow.config`
- Successful run outputs: `aws-run-nf/`
- Completed AWS Batch task records: `aws-run-nf/pipeline_info/trace.txt`
- Execution summary: `aws-run-nf/pipeline_info/aws-execution-summary.tsv`

The Nextflow execution completed successfully with 20 of 20 tasks reporting exit status 0. The included `pipeline_info/report.html` was generated during a preview run and should not be used as evidence of the completed execution.

## Part C — Cleanup

AWS resources were removed after testing. The manual post-teardown verification is recorded in `teardown-check.txt`.
