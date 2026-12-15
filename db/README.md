# Database Layer (`db/`)

SQLite persistence, ingestion loader, and query helpers for the `variant-call` and `chip-gr` genomics pipelines.

## Directory Structure

```text
db/
├── __init__.py                     # connect_db() and init_db(); turns on foreign keys for every connection
├── schema.sql                      # Core SQLite DDL (tables, primary/foreign keys, constraints)
├── seed.sql                        # Registered pipeline versions and the settings each accepts
├── load.py                         # CLI and Python API for ingesting run metadata and outputs
├── fetch.py                        # Downloads one run's result tables from S3 (or local storage) for load.py
└── queries/
    ├── __init__.py
    ├── chip_gr_results.py          # Query helpers for ChIP-seq peaks, annotations, DE, PCA/signal, signal curve, QC and motifs
    ├── run_history.py              # Query helpers for run records and execution history
    └── variant_call_results.py     # Query helpers for variant calling results
```

Related folders in the repository:
* **Pipeline scripts (`bin/`):** the ChIP-seq stages and `run_pipeline.sh`, which writes the tables this loader reads
* **Tests (`tests/`):** `test_db_integrity.py` covers this module
* **Web layer (`web/`):** the Dash web app that reads this database
* **Docs (`docs/`):** one `README_SCRUM3-<n>.md` per pipeline stage

## Foreign Keys

SQLite turns foreign keys off for every new connection, so they have to be turned on each time:
* `schema.sql` and `seed.sql` both start with `PRAGMA foreign_keys = ON;`.
* `connect_db()` in `db/__init__.py` runs the same PRAGMA on every connection. The loader and every query helper connect through it.

If you open the database another way (for example the `sqlite3` shell), run `PRAGMA foreign_keys = ON;` first.

## Quick Start

Run every command below from the repository root.

### 1. Initialize and Seed the Database
Create a new SQLite database and load the registered pipeline versions (`variant-call` `1.0.0`; `chip-gr` `1.0.0`, `1.1.0` and `1.1.1`) and the settings each version accepts:

```bash
sqlite3 chip_gr.db < db/schema.sql
sqlite3 chip_gr.db < db/seed.sql
```

Or from Python: `from db import init_db; init_db("chip_gr.db")`.

`python -m db.load` (below) does the same before it loads anything, so this step is optional: a new database file is set up, and a database made before a schema change gets the new tables and settings. Nothing already stored is changed.

### 2. Load Pipeline Runs
Use `db.load` to ingest sample metadata and one or more pipeline run folders (local folders, or run folders in S3 with `--from-storage`):

```bash
python3 -m db.load chip_gr.db <metadata.tsv> <run_dir_1> [<run_dir_2> ...]
```

* **`<metadata.tsv>`:** a tab-separated sample table with a `sample_id` column and optional `sex`, `population`, `family`, `father`, `mother`, `phenotype` and `is_synthetic_phenotype` columns (the variant-call sample metadata). It is not the ChIP-seq `samplesheet.csv`. For a ChIP-seq run, pass `""` to skip it: the samples come from the run's `manifest.json` instead.
* **`<run_dir>`:** one of:
  * a **ChIP-seq `out/` folder** as `run_pipeline.sh` writes it. The loader finds each table in its subfolder (`consensus/`, `stats/`, `annotation/`, `signal/`, `motifs/`, `multiqc/`, `filtered/`, `peaks/`). No `manifest.json` is needed; the run's details come from the options below, then the web app's `run_config.json`, then the folder itself (see *ChIP-seq run details*).
  * a folder with a **`manifest.json`** at its top (pipeline `name`, `version`, `implementation`, `run_id`, start and finish times, samples and outputs), with its tables directly inside it. The `variant-call` pipeline's publish folder has this layout (`manifest.json`, `samples.tsv`, `variants.tsv`). The AWS Batch variant-call job saves only `manifest.json`, the VCF and the MultiQC report; without `variants.tsv`, the variants are read from the VCF. Its `manifest.json` makes its own `run_id` (time plus a random suffix), not the web app's run number.
  * A folder with neither is skipped.
* **Re-running is safe:** a run whose `run_id` is already in the database is skipped. Each run is loaded in its own transaction, so a failed load leaves nothing half-written; the error is printed and the folders after it are not loaded. Metadata sample rows are updated in place (`ON CONFLICT ... DO UPDATE`).

### Loading a run from S3

The web app sends each run's results to `runs/<run_id>/outputs/` in the bucket and saves the job request next to it as `runs/<run_id>/run_config.json`. To load a run from there:

```bash
S3_BUCKET=<bucket> AWS_REGION=<region> python3 -m db.load chip_gr.db "" runs/12/outputs/ --from-storage
```

* The bucket comes from `S3_BUCKET` (the same setting as the web app, through `web/storage.py`), so changing to a new bucket means changing only that setting. You need read access (list and get) to the bucket.
* Without `S3_BUCKET`, the same command reads the local folder in `LOCAL_STORAGE_DIR` (default `web_storage/`), which is handy for testing.
* Only the result tables are downloaded (to a temporary folder), never the BAMs, bigWigs or FASTQs.
* `runs.folder` stores the run's S3 address, for example `s3://<bucket>/runs/12/outputs/`.

### ChIP-seq run details

For a ChIP-seq `out/` folder, each detail comes from the first of these that has it:

The job's settings are read from `run_config.json`: from its `parameters` (what the web app sends to a Batch job definition, where `none` means not given) or from the `--flag value` pairs of `containerOverrides.command` (older requests).

| Detail | Option | Web `run_config.json` | Otherwise |
| :--- | :--- | :--- | :--- |
| `run_id` | `--run-id` (one folder only) | `RUN_ID` | the run number in `runs/<run_id>/outputs/`, or the folder's name |
| Pipeline version | `--pipeline-version` | `PIPELINE_VERSION` | `1.0.0` (implementation is always `bash`) |
| `exit_status` | `--exit-status` | - | `success` if `multiqc/qc_summary.tsv` exists (MultiQC is the last stage), else `incomplete` |
| `started_at`, `finished_at` | `--started-at`, `--finished-at` | - | the time of loading |
| `samplesheet` | `--samplesheet` | `inputs.samplesheet` | the job's `input` setting |
| `reference` | `--reference` | the job's `fasta`, `index` or `index_archive` setting | `NULL` |
| Settings (`run_params`) | - | every job setting, plus `job_definition` and `run_name` | none |

The pipeline and the web app don't record when a Batch job started and finished, or whether it succeeded, so pass those with the options until the platform records each Batch job's status.

Samples and their condition come from `qc_summary.tsv` (or `alignment_stats.tsv`), which list both IPs and inputs. `run_samples.library_type` stores the sample's assay (`ip` or `input`).

### 3. Query Results in Python
```python
from db.queries.chip_gr_results import (
    get_chip_gr_differential_binding, get_chip_gr_motifs, get_chip_gr_qc, get_chip_gr_signal_profile,
)
from db.queries.run_history import list_run_history, get_run_summary, get_run_params, get_pipeline_settings
from db.queries.variant_call_results import get_variant_call_summary, get_variant_call_variants

runs = list_run_history("chip_gr.db", pipeline_name="chip-gr")   # each row includes min_ips, the threshold the run used
settings_1_1_0 = get_pipeline_settings("chip_gr.db", "chip-gr", "1.1.0")  # [{"name": "min_ips", "default_value": "2", "allowed_values": ["1", "2", "3"], ...}]

sig_sites = get_chip_gr_differential_binding(
    db_path="chip_gr.db",
    run_id="<run_id>",
    significant_only=True,
)

qc = get_chip_gr_qc("chip_gr.db", "<run_id>")            # one row per sample
curve = get_chip_gr_signal_profile("chip_gr.db", "<run_id>")  # one row per IP and bin, for the profile plot
settings = get_run_params("chip_gr.db", "<run_id>")     # e.g. {"genome_size": "1700000", "threads": "2"}
```

## Schema Overview

| Table | Purpose |
| :--- | :--- |
| `pipelines` | Registered pipeline names, versions, and implementations (`nextflow`, `snakemake`, `bash`) |
| `pipeline_settings` | The settings each pipeline version accepts: `name`, `label`, `default_value`, `allowed_values` (comma-separated), `description`. `chip-gr` `1.1.0` and `1.1.1` have `min_ips` (default 2, accepted 1 to 3, the same as the New run form) |
| `runs` | Run execution metadata (`run_id`, `pipeline_id`, timestamps, `exit_status`, `platform`, `executor`, `samplesheet`, `reference`, `folder`) |
| `samples` | Biological sample metadata (`sample_id`, `sex`, `population`, pedigree, `phenotype`) |
| `run_samples` | Per-run sample assignments, experimental conditions (e.g., `dex_0min`, `dex_15min`), and `library_type` |
| `variants` | Variant calls (`chrom`, `pos`, `ref`, `alt`, `qual`, `filter`) for `variant-call` runs |
| `run_params` | Each run's settings, one row per setting (`name`, `value`), e.g. `genome_size`, `threads` |
| `outputs` | Tracked output file paths and `sha256` checksums per run |
| `chip_peaks` | Consensus ChIP-seq peaks (`chrom`, `start`, `end`, `q_value`, `signal_value`, `is_consensus`, `sample_count`) |
| `chip_peak_annotations` | Peak-to-nearest-gene annotations (`feature_id`, `gene_symbol`, `tss_distance`, `within_50kb_tss`, `is_gr_target`, `is_gapdh_control`) |
| `chip_differential_binding` | Differential binding statistics (`base_mean`, `log2_fold_change`, `fold_change`, `pvalue`, `padj`, `is_significant`) |
| `chip_signal_pca` | Replicate PCA coordinates, variance explained, `mean_gained_peak_signal`, and `mean_tss_signal` |
| `chip_motifs` | Enriched DNA sequence motifs (`consensus`, `alt_name`, `log_evalue`, `evalue`, `rank`) |
| `chip_qc` | Per-sample QC (`input_reads`, `aligned_reads`, `duplicate_reads`, `kept_reads`, `peak_count`) and each IP's `library_size` and `size_factor` |
| `chip_signal_profile` | The average signal curve around gained peaks: each IP's `value` in every `bin`, with the bin's `offset_bp` from the peak centre and its `bin_label` |

## Keys and Relationships

Every result table has `run_id` as a foreign key to `runs`, so each result belongs to exactly one run. `pipelines` has `UNIQUE (name, version, implementation)`, and `runs.pipeline_id` points to it.

```mermaid
erDiagram
    pipelines ||--o{ runs : "pipeline_id"
    pipelines ||--o{ pipeline_settings : "pipeline_id"
    runs ||--o{ run_samples : "run_id"
    samples ||--o{ run_samples : "sample_id"
    runs ||--o{ outputs : "run_id"
    runs ||--o{ variants : "run_id"
    runs ||--o{ chip_peaks : "run_id"
    chip_peaks ||--o{ chip_peak_annotations : "run_id, peak_id"
    runs ||--o{ chip_differential_binding : "run_id"
    runs ||--o{ chip_signal_pca : "run_id"
    samples ||--o{ chip_signal_pca : "sample_id"
    runs ||--o{ chip_motifs : "run_id"
    runs ||--o{ run_params : "run_id"
    runs ||--o{ chip_qc : "run_id"
    samples ||--o{ chip_qc : "sample_id"
    runs ||--o{ chip_signal_profile : "run_id"
    samples ||--o{ chip_signal_profile : "sample_id"
```

| Table | Primary key | Foreign keys |
| :--- | :--- | :--- |
| `pipelines` | `pipeline_id` | - |
| `pipeline_settings` | `(pipeline_id, name)` | `pipeline_id` → `pipelines` |
| `runs` | `run_id` | `pipeline_id` → `pipelines` |
| `samples` | `sample_id` | - |
| `run_samples` | `(run_id, sample_id)` | `run_id` → `runs`, `sample_id` → `samples` |
| `variants` | `variant_id` | `run_id` → `runs` |
| `outputs` | `(run_id, path)` | `run_id` → `runs` |
| `chip_peaks` | `(run_id, peak_id)` | `run_id` → `runs` |
| `chip_peak_annotations` | `annotation_id` | `run_id` → `runs`, `(run_id, peak_id)` → `chip_peaks` |
| `chip_differential_binding` | `(run_id, feature_id)` | `run_id` → `runs` |
| `chip_signal_pca` | `id`, unique `(run_id, sample_id)` | `run_id` → `runs`, `sample_id` → `samples` |
| `chip_motifs` | `(run_id, motif_id)` | `run_id` → `runs` |
| `run_params` | `(run_id, name)` | `run_id` → `runs` |
| `chip_qc` | `(run_id, sample_id)` | `run_id` → `runs`, `sample_id` → `samples` |
| `chip_signal_profile` | `(run_id, sample_id, bin)` | `run_id` → `runs`, `sample_id` → `samples` |

## Pipeline Input File Mappings & Rules

* **`variant-call` (`1.0.0`, `nextflow` / `snakemake` / `aws-batch`):** Ingests called variants from `variants.tsv` (`chrom`, `pos`, `ref`, `alt`, `qual`, `filter`) into `variants`. When the folder has no `variants.tsv`, they come from the run's VCF (the one listed in the manifest's outputs, else the only `*.vcf.gz` in the folder): one row per VCF record, `ALT` as written (a multi-allelic site stays one row, e.g. `A,T`), `QUAL` `.` stored as `NULL` and `FILTER` `.` as `PASS`. On the smoke run this gives the same 2,965 rows as `variants.tsv`. With neither, the run still loads and the loader prints a warning that it found no variants. It also records output file paths and `sha256` checksums from `manifest.json` in `outputs`, and links run/sample execution metadata across `runs`, `samples`, and `run_samples`.
* **`consensus_peaks.bed` (`chip_peaks`):** Read by column position (`chrom`, `start`, `end`, `peak_id`, number of IPs). A header line, if present, is skipped. The number of IPs is stored as `sample_count`. `is_consensus` is always 1, because `consensus_counts.py` only writes peaks called in at least `--min-ips` IPs. BED has no q-value or signal, so `q_value` and `signal_value` stay `NULL`.
* **`nearest_genes.tsv` (`chip_peak_annotations`):** One row per peak with its nearest gene by TSS. `within_50kb_tss` is 1 when that TSS is within 50 kb. `is_gr_target` is 1 when the nearest gene is one of the research request's GR-induced genes (FKBP5, TSC22D3, PER1, DUSP1, ZBTB16, KLF9, ERRFI1, SGK1, ANGPTL4; the same list as `web/pipelines.py`, checked by a test), and `is_gapdh_control` when it is GAPDH. This is the nearest-TSS rule. The rule for which peaks count toward a named gene hasn't been chosen yet, and these columns will follow that choice.
* **`de_results_annotated.tsv` (`chip_differential_binding`):** Read first; if it is missing, `de_results.tsv`, then `differential_binding.tsv`. `gene_symbol` comes from its `gene_name` column (the peak ID when there is none). `is_significant` follows the pipeline's `status` column: `gained` or `lost` with `padj < 0.05` is 1, and `no_padj` or a missing `padj` is always 0. If a table has no `status` column, the loader applies the same rule as the pipeline: `padj < 0.05` and a fold change above 1.5 or below 1/1.5.
* **Differential Significance (`significant_only=True`):** Returns rows with `padj < 0.05` and either gained (`fold_change > 1.5`) or lost (`fold_change < 1/1.5`) binding, the same cutoffs as `differential_binding.py`.
* **`ip_scaling_pca.tsv`, `pca_variance.tsv`, & `gained_signal_profile.tsv` (`chip_signal_pca`):** One row per IP with its PC1/PC2 coordinates and the variance each explains. `mean_gained_peak_signal` is that IP's average signal across the profile in `gained_signal_profile.tsv` (written by `average_signal.py`). `mean_tss_signal` stays `NULL` until a TSS profile is generated. Library sizes and size factors are stored in `chip_qc`.
* **`gained_signal_profile.tsv` (`chip_signal_profile`):** the whole curve behind `gained_profile.png`: one row per IP and bin (plotProfile writes 400 bins over ±2 kb of each gained peak's centre). `offset_bp` is the bin's centre, spread evenly between the first and last tick labels (`-2.0Kb` … `2.0Kb`); it is `NULL` if those labels can't be read. `bin_label` keeps plotProfile's labels (`-2.0Kb`, `center`, `2.0Kb`). The curve is loaded even when the PCA tables are missing.
* **`motifs.tsv` (`chip_motifs`):** The pipeline's SEA output (`motifs/motifs.tsv`, written by `sea_motif_enrichment.py`), with columns `rank`, `motif_id`, `motif_alt_id`, `consensus`, `log_evalue`. `motif_alt_id` (e.g. `NR3C1`) is stored as `alt_name`. The pipeline writes only the log E-value, so `evalue` stays `NULL`. SEA's raw `sea_results.tsv` is not read.
* **`qc_summary.tsv` (`chip_qc`):** one row per sample (IPs and inputs) with its read counts and peak count. If `qc_summary.tsv` is missing, the same values come from `alignment_stats.tsv` and `peak_counts.tsv`. Each IP's `library_size` and `size_factor` come from `size_factors.tsv` (or `library_sizes.tsv`); inputs have none.
* **`outputs` for a ChIP-seq `out/` folder:** each table the loader read, with its path inside `out/` and a `sha256` the loader works out.

## Known Limitations

These are known gaps that later work will change:
* **The web app doesn't read this database yet:** `web/db.py` keeps its own run records until it is switched over.
* **A run can only be stored once it has finished:** `runs.finished_at` and `runs.exit_status` are `NOT NULL`. A ChIP-seq run's times are the time of loading unless given with `--started-at` and `--finished-at`, because the platform doesn't record Batch job status yet.
* **The `min_ips` setting** (how many IPs must call a peak for it to count as a consensus peak) is stored in `run_params` when the job passes it. `list_run_history` shows it for every `chip-gr` run: the run's own value, else its version's default from `pipeline_settings`, else 2 (`1.0.0` always used 2). The accepted values are set in `seed.sql` only; re-running `seed.sql` (or `init_db`) updates an existing database.
* **Named genes** use the nearest-gene rule until the team chooses a rule.
* **Missing sample details get variant-call defaults:** a variant-call sample with no `condition` gets `unaffected`, and one with no `library_type` gets `paired`.

## Running Tests

Run the test suite from the repository root (CI runs the same commands). The web tests need the web app's packages:

```bash
pip install -r web/requirements.txt
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

`tests/test_db_integrity.py` checks the foreign keys and unique constraints, that registering a pipeline version twice is harmless, that loading a run twice is skipped, and that a missing `padj` is never significant. `tests/test_db_chip_gr_output.py` loads a folder laid out like `run_pipeline.sh`'s `out/` (with and without the web's `run_config.json`, in both its command and its `parameters` form, finished and unfinished, with no motifs), checks the signal curve and its bin positions, checks the command-line options, and loads a run through `--from-storage` from a local storage folder. `tests/test_db_pipeline_settings.py` checks that `chip-gr` `1.0.0`, `1.1.0` and `1.1.1` are registered, that `1.1.0` and `1.1.1` have `min_ips` with its default and accepted values (and `1.0.0` has none), that seeding twice adds no duplicates, and that run history shows each run's threshold.
