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
| 97b5219 | 87/87 | PASS |
| 548bc1a | 101/101 | PASS |
| 3d16974 | 111/111 | PASS |
| ca47535 | 123/123 | PASS |

The latest integrated main commit reviewed was 3d16974.
PRs #38 through #43 have been merged.

The SCRUM3-74 branch at ca47535 includes the additional
SCRUM3-73 automatic ingestion implementation at 9050b7a.

Test command:

    PYTHONPATH=. python -m unittest discover -s tests -v

Final verification:

- Integrated main: 111/111 tests passed in 2.299 seconds.
- Automatic ingestion: 7/7 tests passed in 0.110 seconds.
- Database-backed pages: 5/5 tests passed in 0.569 seconds.
- Combined development branch: 123/123 tests passed in 2.803 seconds.
- Git diff check: clean.
- Working tree: clean.

SQLite resource warnings and Dash deprecation warnings were
observed but did not cause test failures.

The 123-test result applies to the reviewed development branch.
SCRUM3-73 and SCRUM3-74 were awaiting merge at the time of verification.

## 2. Revised Pipeline Requirement

Eleven targeted checks passed for pipeline version selection,
minimum IP support validation and Batch request configuration.

Verified behavior:

- ChIP-seq v1.0.0 does not expose configurable min_ips.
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

An earlier mismatch between the web submission request and the
variant-calling Batch wrapper was identified during verification.

PR #41 resolves this mismatch by supplying DATA, RESULTS,
REF_NAME, REGION and THREADS as environment overrides without
replacing the container command.

Independent verification of PR #41:

- Targeted web tests: 20/20 passed.
- Complete regression suite: 87/87 passed.
- Nested output retrieval reviewed.
- Fix retained in the integrated main branch.

AWS execution and backend functionality were confirmed by the
team during the December 15 meeting. Independent local verification
was performed against the integrated main commit.

The specific live variant web submission path was not independently
executed during this review.

## 4. Full-Data ChIP-seq Execution

SCRUM3-44 documents successful execution of the full ChIP-seq
dataset through the New Run interface.

- Run: 6
- Pipeline version: 1.1.1
- Batch job ID: ee13ba76-e375-4a10-80d4-4349f9361a99
- Dataset: 12 samples
- Minimum IP support: 2
- Threads: 4
- Status: SUCCEEDED
- Runtime: 2 hours 54 minutes
- S3 output: s3://chip-gr-shiksha-2026/runs/6/outputs/
- Scientific validation: 15/15 checks passed.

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

SCRUM3-44 evidence at commit ac7b1d2 confirms that another
platform instance used the same run ID for a ChIP-seq v1.1.0
smoke run with min_ips=3.

Both runs wrote to the same S3 output folder.

The full-data run completed later, and its saved configuration
was reported to contain genome_size=hs and min_ips=2.

Although successful Batch execution and scientific validation
remain documented, the shared folder prevents an unqualified
conclusion that every stored output belongs exclusively to
the full-data run.

Globally unique run identifiers or isolated output prefixes
would prevent this collision across platform instances.

## 5. Database and Results Integration

SCRUM3-50 provides evidence of ChIP-seq results visualization
and local SQLite ingestion using real CI smoke outputs.

Database loader improvements introduced through PR #39 include:

- Direct VCF ingestion when variants.tsv is unavailable.
- Retrieval of VCF files from storage when required.
- Priority of existing variant tables over VCF files.
- Automatic database initialization.
- Addition of missing tables to older databases.
- Sample library type retrieval from the manifest.
- Warning when no variants are available.

Independent verification:

- Database-specific tests: 33/33 passed.
- Complete regression suite: 94/94 passed.
- Loader improvements retained following PR #42 integration.

Final database integrity checks at 3d16974:

- Scientific database: 15 tables.
- Scientific database integrity check: OK.
- Scientific database foreign-key violations: zero.
- Web database foreign-key enforcement: enabled.
- Web database integrity check: OK.
- Web database foreign-key violations: zero.

These checks were performed using initialized local databases.

### AWS Results Ingestion

PR #39 documents successful ingestion of actual AWS
variant-calling smoke outputs from S3:

- 2,965 variants.
- 2,928 PASS variants.
- Three samples.
- Repeated ingestion skipped.
- No foreign-key violations reported.

SCRUM3-44 review evidence also documents ingestion of the
full ChIP-seq run:

- 11,683 peaks.
- 105 motifs.
- Twelve samples.

Live ingestion findings are based on documented teammate
verification.

### Variant Results Visualization

PR #42 extends the variant results page to support the
project database while retaining Assignment 10 compatibility.

Verified functionality includes:

- Variant-specific run selection.
- Run settings and genomic region.
- Sample and variant summaries.
- Variant filtering and visualization.
- QC information when available.
- Output metadata and file references.
- Rejection of ChIP-seq runs on the variant results page.

The final merged implementation retains the PR #39 loader fixes
and adds manifest-derived settings and QC information.

### Automatic Database Ingestion

SCRUM3-73, PR #44, introduces automatic ingestion of completed
runs into the scientific project database.

Verified at commit 9050b7a as part of the combined review:

- Successful ChIP-seq run ingestion.
- Variant-specific Batch output folder retrieval.
- Duplicate ingestion prevention.
- Failed and running jobs are not ingested.
- Missing output and loader error handling.
- Batch execution status remains unchanged on ingestion failure.

All seven targeted tests passed.

Automatic ingestion requires PROJECT_DB to be configured and
is triggered during Batch status refresh. Failed ingestion
provides a manual retry command.

The implementation was independently tested locally and was
awaiting merge at the time of verification.

### Database-Backed Run History and Results

SCRUM3-74 at ca47535 introduces project database integration
with run history and ChIP-seq results.

Verified functionality:

- Project database run history.
- Run-specific settings and consensus peak counts.
- Database-backed QC, peak counts, PCA and motif results.
- Variant results navigation when database paths match.
- File-based fallback when database records are unavailable.

Volcano plots, named-gene tables, signal images and downloads
remain file-based.

All five targeted tests passed. The combined SCRUM3-73 and
SCRUM3-74 regression suite passed 123/123 tests.

The implementation was awaiting merge at the time of verification.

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

PR #40 documents successful live backfill of all four release
records and refusal to overwrite existing records.

The backfill dry run was repeated successfully against the
integrated main branch.

Live S3 creation was documented by the implementing team member.
Live UI display was not independently exercised during this review.

## 6. Integration Issues and Resolutions

| Issue | Resolution |
|---|---|
| Configurable minimum IP support | Runner, CI and web settings implemented |
| Duplicate run submission | Prevention implemented and regression-tested |
| Incorrect local run status | Corrected and regression-tested |
| Missing variant-calling source | Integrated through PR #23 |
| Bowtie2 index prefix failure | Corrected in ChIP-seq v1.1.1 |
| Incompatible samplesheet and reference | Validation added through PR #36 |
| Missing version-specific database settings | PR #37 merged and tested |
| AWS variant outputs lacking variants.tsv | PR #39 merged and tested |
| Missing S3 release records | PR #40 merged and tested |
| Variant web-to-Batch configuration mismatch | PR #41 merged and tested |
| Variant-specific results integration | PR #42 merged and tested |
| Web database foreign-key enforcement | PR #43 merged and verified |
| Automatic database ingestion | PR #44 implemented and locally tested; merge pending |
| Database-backed history and ChIP-seq results | SCRUM3-74 implemented and locally tested; merge pending |
| Shared S3 run-folder collision | Identified and documented; resolution pending |

## 7. Verification Summary

| Verification Area | Status |
|---|---|
| Integrated main regression testing | PASS: 111/111 |
| Combined development branch regression testing | PASS: 123/123 |
| Targeted settings validation | PASS: 11/11 |
| Both pipeline releases | Documented deployment evidence |
| AWS smoke execution of both pipelines | Documented execution evidence |
| Full-data ChIP-seq AWS execution | PASS: 15/15 documented checks; shared-folder limitation |
| ChIP-seq visualization and local ingestion | Verified from SCRUM3-50 evidence |
| Database loader fixes | PASS: 33/33 database tests |
| Database integrity | PASS: zero foreign-key violations in initialized databases |
| Variant AWS-to-SQLite ingestion | Documented PR #39 evidence |
| Full ChIP-seq database ingestion | Documented SCRUM3-44 evidence |
| S3 release-record implementation | PASS: 10/10 targeted tests |
| Live S3 release-record creation | Documented PR #40 evidence |
| Release metadata display | Implementation reviewed and locally tested |
| Variant web-to-Batch configuration | Corrected and regression-tested |
| Variant results visualization | Implemented and regression-tested |
| Automatic database ingestion | PASS: 7/7; merge pending |
| Database-backed pages | PASS: 5/5; merge pending |
| Shared S3 run-folder isolation | Unresolved |

## 8. Limitations and Outstanding Dependencies

AWS execution and backend functionality were confirmed by the
team during the December 15 meeting and supported by documented
deployment, execution and ingestion evidence.

Independent verification focused on local regression tests,
source inspection and database integrity checks.

Remaining dependencies:

- Merge SCRUM3-73 and SCRUM3-74 into main.
- Configure PROJECT_DB for automatic ingestion.
- Configure VARIANT_DB to use the project database where required.
- Confirm live automatic ingestion and database-backed navigation.
- Confirm live variant web submission and release metadata display.
- Isolate S3 output folders across platform instances.

SQLite resource warnings and Dash DataTable deprecation warnings
remain non-blocking maintenance items.

## 9. Related Evidence

- SCRUM3-43: Revised pipeline requirement.
- SCRUM3-44: AWS deployment and full-data execution.
- SCRUM3-45: Database ingestion.
- SCRUM3-46: Job submission and run history.
- SCRUM3-50: ChIP-seq results verification.
- SCRUM3-51: Variant results and additional feature.
- SCRUM3-54: Frontend integration verification.
- SCRUM3-73: Automatic ingestion and repository documentation.
- SCRUM3-74: Database-backed run history and results.

Related pull requests:

- PR #38: Release and full-run evidence.
- PR #39: Variant-calling database loader fixes.
- PR #40: S3 release records.
- PR #41: Variant Batch configuration.
- PR #42: Variant results integration.
- PR #43: Web database foreign-key enforcement.
- PR #44: Automatic ingestion and repository documentation.

## Conclusion

Independent backend regression testing was completed successfully
for the reviewed implementations.

The integrated main branch passed 111/111 tests. The combined
development branch containing automatic ingestion and database-backed
pages passed 123/123 tests.

Both pipeline deployments, full-data ChIP-seq execution and AWS
results ingestion are supported by documented teammate evidence
and the December 15 team meeting.

The revised pipeline requirement, variant Batch configuration,
database loader fixes, variant results integration and S3
release-record feature have been reviewed and regression-tested.

SCRUM3-53 verification findings are documented, with outstanding
merge dependencies and live integration limitations explicitly
recorded.
