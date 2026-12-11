# SCRUM3-54 Verification Notes — Validate frontend, results pages and scientific outputs

Part of SCRUM3-52 (Perform end-to-end platform testing). This covers the
frontend/results/scientific-output half of that ticket; backend/pipeline
execution (AWS job submission, S3 upload/download) is SCRUM3-53.

Tested against:
- `origin/SCRUM3-31-shiksha-form-submit` (New Run form, version-gating, job
  request building) — not yet merged to `main` at time of testing.
- `docs/SCRUM3-50-verification` (Results page) — built on `main`.

## Acceptance criteria covered

### 1. Pipeline and version selection, input selection, default settings

- Confirmed both pipelines selectable from the top-right Pipeline dropdown
  (ChIP-seq: GR binding, Variant calling).
- ChIP-seq version dropdown: 1.0.0 and 1.1.0 both selectable. (1.1.0 is
  currently `"released": False` in the registry, so it does not show in the
  dropdown on an unmodified checkout — confirmed intentionally by
  temporarily flipping the flag locally for this test, then reverting.)
- Confirmed `min_ips` field (the 1.1.0-only setting) is hidden at version
  1.0.0 and appears correctly at version 1.1.0 — version-gating via
  `form_fields()` works as intended.
- Confirmed default values populate correctly: threads defaults to 4,
  min_ips defaults to 2, genome_size left blank falls back to the dataset's
  own default (1700000 for smoke).
- Confirmed the "Reference" (dataset) dropdown correctly offers smoke/full
  with accurate help text.

### 2. Input validation (samplesheet, settings)

Confirmed the form rejects bad input clearly, before anything is submitted:

- Samplesheet with wrong/missing columns (tested with an unrelated
  samplesheet) → rejected with "Missing columns: assay, condition,
  control_id, replicate."
- Samplesheet uploaded at the bucket root instead of inside a folder →
  rejected with "Choose a samplesheet inside a folder (such as
  smoke/samplesheet.csv), not at the top of the bucket."
- `min_ips = 0` → rejected with "Minimum IPs per consensus peak must be a
  whole number from 1 to 6."
- Non-numeric input in `min_ips` is blocked client-side (numeric stepper
  input), so it cannot even be typed — an extra layer beyond the backend
  `_int_setting()` range check.

### 3. Valid submission / job request building

Submitted a valid run (smoke dataset, correct samplesheet, min_ips=2,
version 1.1.0). Result:

- Run saved correctly ("Run 1: test1 (chip-gr 1.1.0)").
- Correctly reported "Not sent to AWS Batch: the files are in local
  storage, which a Batch job cannot read. Set S3_BUCKET to start runs on
  AWS." — expected graceful degradation on a local-storage setup, not a
  crash or silent failure.
- `runs/1/run_config.json` (under `web_storage/`) inspected directly and
  confirmed correct: job queue `chipgr-fargate-queue`, job definition
  `chip-gr-1-1-0`, all file paths correctly resolved against the smoke
  reference data, and `"min_ips": "2"` present in the parameters —
  confirming the setting flows end-to-end from form to job request.

### 4. Results pages for both pipelines

**ChIP-seq** (see README_SCRUM3-50.md for full detail): all 7 results
sections verified against real pipeline output — QC, peaks per IP,
gained/lost sites (volcano), replicate agreement (PCA), signal around
gained sites, named genes, motifs at strongest sites. SQLite retrieval
confirmed to match raw pipeline files exactly.

**Variant-call**: tested on demo data only, generated via
`python -m web.make_demo_variant_db` — not on a real variant-call
pipeline run, since that pipeline (PR #23) is not yet merged. Both
demo runs:
- `vc-smoke-nf` (nextflow): Samples table (8 samples), Sites section
  (filter/type/Ts-Tv bar charts + quality histogram + sortable paginated
  table). Counts internally consistent: 368 PASS + 16 LowQual + 16 LowDP =
  400; 323 SNP + 62 indel + 15 multiallelic = 400.
- `vc-smoke-smk` (snakemake): same checks, independently generated data,
  counts consistent (377 PASS + 14 LowDP + 9 LowQual = 400; 315 SNP + 61
  indel + 24 multiallelic = 400).
- Confirmed click-to-filter interactivity: clicking a bar (e.g. "LowQual")
  correctly narrows the sites table and the site-count note to just that
  category.

### 5. Scientific outputs

- ChIP-seq: QC metrics, peak counts, PCA separation (PC1 91% variance
  cleanly separating 0min vs 15min), motif results (NR3C2/NR3C1 — GR's own
  gene family — ranking at the top), named-gene behavior including a
  working negative control (GAPDH) — all verified with real data in
  SCRUM3-50.
- Variant-call: Ts/Tv ratios and site-type breakdowns are internally
  consistent and in a biologically plausible range for both demo runs.

## Notes / follow-ups

- 1.1.0 is still marked `"released": False` in `web/pipelines.py` on
  `main` — intentional per the team, not a bug. Testing required
  temporarily flipping this flag locally (reverted after testing, not
  committed).
- Confirmed the AWS Batch job queue name change (`chipgr-fargate-queue`,
  from PR #27 review) is correctly used in a real generated job request.
- Backend/AWS execution itself (actual job running, S3 upload/download,
  live status updates) is out of scope here — covered by SCRUM3-53.
