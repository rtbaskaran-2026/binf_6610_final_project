# SCRUM3-53: Validate Pipeline Execution and Backend Integration

## Objective

Validate pipeline execution and backend integration across the
ChIP-seq and variant-calling pipelines, including version selection,
pipeline settings, AWS Batch submission, S3 storage, database
ingestion, run history and results retrieval.

## 1. Regression Testing

Regression testing was performed throughout Sprint 2 and during
subsequent integration reviews.

| Commit | Tests Passed | Status |
|---|---:|---|
| e2a598a | 61/61 | PASS |
| 1f7e6a2 | 63/63 | PASS |
| 9cd9f23 | 79/79 | PASS |
| c502320 | 86/86 | PASS |
| ad39ce9 | 94/94 | PASS |
| 7cd9f0f | 96/96 | PASS |

The latest main commit reviewed was f6c97ef, which includes
PR #40 for the S3 release-record feature.

Commit ad39ce9 was independently tested on the
SCRUM3-45-loader-fixes branch. PR #39 was reviewed and approved
but was awaiting merge at the time of verification.

Commit 7cd9f0f was independently tested on the
SCRUM3-51-shiksha-release-records branch. PR #40 was subsequently
approved and merged into main.

Test command:

    PYTHONPATH=. python -m unittest discover -s tests -v

- Loader-fixes branch: 94/94 tests passed in 1.561 seconds.
- Release-record branch: 96/96 tests passed in 2.537 seconds.

SQLite resource warnings and Dash deprecation warnings were
observed but did not cause test failures.

Combined regression testing remains pending until PR #39
is merged into main.

## 2. Revised Pipeline Requirement

Eleven targeted checks passed for pipeline version selection,
minimum IP support validation and Batch request configuration.

Verified behavior:

- ChIP-seq v1.0.0 does not expose the configurable min_ips setting.
- ChIP-seq v1.1.x supports configurable minimum IP support.
- The web interface accepts values 1, 2 and 3.
- The default value is 2.
- Empty settings resolve to the default.
- Unsupported web setting values are rejected.
- The selected threshold is included in the Batch job request.
- Pipeline settings are represented in run history.

The smoke dataset produced 67 consensus peaks at the default
threshold and 56 peaks at min_ips=3.

## 3. AWS Deployment and Execution

Deployment and execution evidence was reviewed from SCRUM3-44.

Verified releases:

- ChIP-seq v1.0.0
- ChIP-seq v1.1.0
- ChIP-seq v1.1.1
- Variant calling v1.0.0

Versioned ECR images and active AWS Batch job definitions were
documented for both pipelines.

Both pipelines completed AWS smoke execution successfully.

Variant-calling smoke job:

- Job ID: b97d01d0-2459-4b40-b7fd-793af02ed265
- Status: SUCCEEDED
- Outputs: filtered VCF, VCF index, manifest and MultiQC report.

Submission of the variant-calling job through the web interface
remains unverified.

Independent inspection of the generated Batch requests for both
Nextflow and Snakemake identified a configuration mismatch between
the web submission command and the deployed variant-calling
Batch wrapper.

The web request overrides the command with a workflow invocation,
while the Batch wrapper uses DATA, RESULTS and reference-related
environment settings. Dataset-specific environment overrides
are not supplied by the current web request.

This finding was communicated to the relevant team member.
No live AWS job was submitted during this verification.

## 4. Full-Data ChIP-seq Execution

The updated SCRUM3-44 evidence documents successful execution
of the full ChIP-seq dataset through the New Run interface.

- Run: 6
- Pipeline version: 1.1.1
- Batch job ID: ee13ba76-e375-4a10-80d4-4349f9361a99
- Dataset: 12 samples
- Minimum IP support: 2
- Threads: 4
- Status: SUCCEEDED
- Runtime: 2 hours 54 minutes
- S3 output: s3://chip-gr-shiksha-2026/runs/6/outputs/
- Scientific validation: 15/15 checks passed

Reported results:

- 11,683 consensus peaks tested.
- 11,679 gained peaks and zero lost peaks.
- PCA separation between untreated and treated samples.
- All nine named GR-responsive genes passed the implemented
  proximity checks.
- No gained sites near the GAPDH negative control.

The gene-body versus TSS proximity definition remains a
documented decision requiring clarification.

### S3 Run-Folder Collision

The updated SCRUM3-44 evidence at commit ac7b1d2 confirms
that another platform instance used the same run ID for a
ChIP-seq v1.1.0 smoke run with min_ips=3.

Both runs wrote to the same S3 output folder.

The full-data run completed later, and its saved run configuration
was reported to contain genome_size=hs and min_ips=2.

Although the successful Batch execution and scientific validation
remain documented, the shared folder prevents an unqualified
conclusion that every stored output belongs exclusively to the
full-data run.

Globally unique run identifiers or isolated output prefixes
would prevent this collision across platform instances.

## 5. Database and Results Integration

SCRUM3-50 provides evidence of ChIP-seq results visualization
and local SQLite ingestion using real CI smoke outputs.

Additional database loader fixes were reviewed and independently
tested at commit ad39ce9 on SCRUM3-45-loader-fixes.

Verified improvements:

- Direct VCF ingestion when variants.tsv is unavailable.
- Retrieval of VCF files from storage when required.
- Priority of existing variant tables over VCF files.
- Automatic database initialization.
- Addition of missing tables to older databases.
- Sample library type retrieval from the manifest.
- Warning when no variants are available.

Database-specific tests: 33/33 passed.

Complete regression suite: 94/94 passed.

These independent tests used local fixtures and a local storage
backend.

### AWS Results Ingestion

PR #39 documents successful ingestion of the actual AWS
variant-calling smoke outputs from S3:

- 2,965 variants.
- 2,928 PASS variants.
- Three samples.
- Repeated ingestion skipped.
- No foreign-key violations reported.

The SCRUM3-44 review also confirms database ingestion of the
full ChIP-seq run:

- 11,683 peaks.
- 105 motifs.
- Twelve samples.

These live ingestion findings are based on documented teammate
verification rather than independent AWS access.

PR #39 was independently reviewed and approved.

### Variant Results Visualization

The existing variant-specific visualization page uses the
Assignment 10 database and run-selection mechanism.

Independent code inspection identified that the generic web
run-results path does not yet demonstrate integration with
these variant-specific plots.

Successful manual ingestion of AWS results into SQLite does
not establish automatic ingestion or visualization through
the web platform.

End-to-end verification of this integration remains pending.

### S3 Release Records

PR #40 implements the selected better-to-have feature.

Independent verification at commit 7cd9f0f:

- Release-record tests: 10/10 passed.
- Complete regression suite: 96/96 passed.
- Backfill dry run: four historical release records generated.
- CD integration reviewed for both pipelines.
- Conditional S3 writes reviewed and tested locally.
- Release metadata display reviewed in New Run and Results.

The release records include pipeline version, Git tag and commit,
image digest, Batch job definition and revision, release time
and CD run information.

PR #40 also documents successful live backfill of all four
release records and refusal to overwrite existing records.

Live S3 verification was reported by the implementing team
member. Independent live UI evidence remains pending.

PR #40 was reviewed, approved and merged into main at f6c97ef.

## 6. Integration Issues and Resolutions

| Issue | Resolution |
|---|---|
| Configurable minimum IP support | Runner option, CI checks and web settings implemented |
| Duplicate run submission | Prevention implemented and regression-tested |
| Incorrect local run status | Corrected and regression-tested |
| Missing variant-calling source on main | Pipeline source integrated through PR #23 |
| Bowtie2 index prefix failure | Corrected in ChIP-seq v1.1.1 |
| Incompatible samplesheet and reference | Validation added through PR #36 |
| Missing version-specific database settings | PR #37 merged and tested |
| AWS variant outputs lacking variants.tsv | PR #39 approved; merge pending |
| Missing S3 release records | PR #40 merged and locally verified |
| Shared S3 run-folder collision | Identified and documented; resolution pending |
| Variant web-to-Batch configuration mismatch | Identified and communicated; resolution pending |
| Variant-specific results integration | End-to-end verification pending |

## 7. Verification Summary

| Verification Area | Status |
|---|---|
| Earlier main regression testing | PASS: 86/86 |
| Loader-fixes branch regression testing | PASS: 94/94 |
| Release-record branch regression testing | PASS: 96/96 |
| Targeted settings validation | PASS: 11/11 |
| Both pipeline releases | Verified from deployment evidence |
| AWS smoke execution of both pipelines | Verified from execution evidence |
| Full-data ChIP-seq AWS execution | PASS: 15/15 documented checks; shared-folder limitation |
| ChIP-seq visualization and local ingestion | Verified from SCRUM3-50 evidence |
| Database loader fixes | PASS: 33/33 database tests |
| Variant AWS-to-SQLite ingestion | Verified from PR #39 execution evidence |
| Full ChIP-seq database ingestion | Verified from SCRUM3-44 review evidence |
| Database loader merge into main | Approved; merge pending |
| S3 release-record implementation | Merged; PASS: 10/10 targeted tests |
| Live S3 release-record creation | Documented in PR #40 |
| Live release metadata display | Awaiting evidence |
| Variant calling through web interface | Configuration mismatch identified |
| Variant results visualization integration | Pending |
| Automatic AWS-to-SQLite integration | Awaiting end-to-end verification |
| Shared S3 run-folder isolation | Unresolved |
| Combined regression testing | Pending remaining implementation merge |

## 8. Limitations and Outstanding Dependencies

Independent live AWS verification was limited by expired AWS
credentials. AWS deployment, execution and ingestion conclusions
are based on documented teammate evidence.

Local regression testing is complete for the reviewed commits.

Remaining integration checks:

- Combined regression testing after PR #39 is merged.
- Successful variant-calling submission through the web interface.
- Integration of AWS variant results with the visualization page.
- Automatic ingestion of AWS results into the scientific database.
- Live display of S3 release metadata.
- Isolation of S3 output folders across platform instances.

## 9. Related Evidence

- SCRUM3-43: Revised pipeline requirement
- SCRUM3-44: AWS deployment and full-data execution
- SCRUM3-45: Database ingestion
- SCRUM3-46: Job submission and run history
- SCRUM3-50: ChIP-seq results verification
- SCRUM3-51: Variant results and additional feature
- SCRUM3-54: Frontend integration verification

Related pull requests:

- PR #38: Release and full-run evidence.
- PR #39: Variant-calling database loader fixes.
- PR #40: S3 release records.

## Conclusion

Independent local backend regression testing has been completed
successfully for the reviewed commits. Both pipeline deployments,
full-data ChIP-seq execution and AWS results ingestion are
supported by documented teammate evidence.

The S3 release-record feature has been independently tested,
reviewed, approved and merged.

SCRUM3-53 remains In Progress pending combined regression testing
and the outstanding end-to-end integration checks.
