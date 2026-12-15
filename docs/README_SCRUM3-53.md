# SCRUM3-53: Validate Pipeline Execution and Backend Integration

## Objective

Validate pipeline execution and backend integration across the
ChIP-seq and variant-calling pipelines, including version selection,
pipeline settings, AWS Batch submission, S3 storage, database
ingestion, run history and results retrieval.

## 1. Regression Testing

Regression testing was performed throughout Sprint 2 as new
implementation changes were integrated.

| Commit | Tests Passed | Status |
|---|---:|---|
| e2a598a | 61/61 | PASS |
| 1f7e6a2 | 63/63 | PASS |
| 9cd9f23 | 79/79 | PASS |
| c502320 | 86/86 | PASS |
| ad39ce9 | 94/94 | PASS |

The latest main commit reviewed was 0773649. Changes since
c502320 were documentation-only.

Commit ad39ce9 was tested separately on the SCRUM3-45-loader-fixes
branch and was not merged into main at the time of verification.

Test command:

    PYTHONPATH=. python -m unittest discover -s tests -v

All 94 tests passed in 1.561 seconds on the loader-fixes branch.
SQLite resource warnings and Dash deprecation warnings were
observed but did not cause test failures.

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
requires separate confirmation.

## 4. Full-Data ChIP-seq Execution

The updated SCRUM3-44 evidence confirms successful execution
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

## 5. Database and Results Integration

SCRUM3-50 provides evidence of ChIP-seq results visualization
and local SQLite ingestion using real CI smoke outputs.

Additional database loader fixes were reviewed and independently
tested at commit ad39ce9 on SCRUM3-45-loader-fixes.

Verified improvements:

- Direct VCF ingestion when variants.tsv is unavailable.
- Selective retrieval of VCF files from storage.
- Priority of existing variant tables over VCF files.
- Automatic database initialization.
- Addition of missing tables to older databases.
- Sample library type retrieval from the manifest.
- Warning when no variants are available.

Database-specific tests: 33/33 passed.
Complete regression suite: 94/94 passed.

These tests used local fixtures and a local storage backend.
They do not independently establish successful live AWS ingestion.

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
| AWS variant outputs lacking variants.tsv | VCF loader fix independently tested; merge pending |

## 7. Verification Summary

| Verification Area | Status |
|---|---|
| Main branch regression testing | PASS: 86/86 |
| Loader-fixes branch regression testing | PASS: 94/94 |
| Targeted settings validation | PASS: 11/11 |
| Both pipeline releases | Verified from deployment evidence |
| AWS smoke execution of both pipelines | Verified from execution evidence |
| Full-data ChIP-seq AWS execution | PASS: 15/15 documented checks |
| ChIP-seq visualization and local ingestion | Verified from SCRUM3-50 evidence |
| Database loader fixes | PASS: 33/33 database tests |
| Database loader merge into main | Pending |
| Variant calling through web interface | Awaiting verification evidence |
| Live AWS results ingestion into SQLite | Awaiting verification evidence |
| S3 release record and platform integration | Awaiting verification evidence |

## 8. Limitations and Outstanding Dependencies

Independent live AWS verification was limited by expired AWS
credentials. AWS deployment and execution conclusions are based
on documented teammate evidence.

Local regression testing is complete for the reviewed commits.
The remaining integration checks depend on confirmation of
SCRUM3-45, variant-calling web execution and the selected
S3 release record feature.

## 9. Related Evidence

- SCRUM3-43: Revised pipeline requirement
- SCRUM3-44: AWS deployment and full-data execution
- SCRUM3-45: Database ingestion
- SCRUM3-46: Job submission and run history
- SCRUM3-50: ChIP-seq results verification
- SCRUM3-51: Variant results and additional feature
- SCRUM3-54: Frontend integration verification

## Conclusion

Local backend regression testing has been completed successfully
for the reviewed commits. Both pipeline deployments and the
full-data ChIP-seq execution are supported by documented evidence.

SCRUM3-53 remains In Progress pending the outstanding end-to-end
integration evidence.
