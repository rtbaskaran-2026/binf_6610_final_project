# Database Layer (`db/`)

SQLite persistence, ingestion loader, and query helpers for the `variant-call` and `chip-gr` genomics pipelines.

## Directory Structure

```text
db/
├── __init__.py                     # connect_db() and init_db(); turns on foreign keys for every connection
├── schema.sql                      # Core SQLite DDL (tables, primary/foreign keys, constraints)
├── seed.sql                        # Seed records for supported pipeline versions
├── load.py                         # CLI and Python API for ingesting run metadata and outputs
└── queries/
    ├── __init__.py
    ├── chip_gr_results.py          # Query helpers for ChIP-seq peaks, annotations, DE, PCA/signal and motifs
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
Create a new SQLite database and load the baseline pipeline definitions (`variant-call` `1.0.0` and `chip-gr` `1.0.0`):

```bash
sqlite3 chip_gr.db < db/schema.sql
sqlite3 chip_gr.db < db/seed.sql
```

Or from Python: `from db import init_db; init_db("chip_gr.db")`.

### 2. Load Pipeline Runs
Use `db.load` to ingest sample metadata and one or more pipeline run folders:

```bash
python3 -m db.load chip_gr.db <metadata.tsv> <run_dir_1> [<run_dir_2> ...]
```

* **`<metadata.tsv>`:** a tab-separated sample table with a `sample_id` column and optional `sex`, `population`, `family`, `father`, `mother`, `phenotype` and `is_synthetic_phenotype` columns (the variant-call sample metadata). It is not the ChIP-seq `samplesheet.csv`. For a ChIP-seq run, pass `""` to skip it: the samples come from the run's `manifest.json` instead.
* **`<run_dir>`:** a folder with a `manifest.json` at its top (pipeline `name`, `version`, `implementation`, `run_id`, start and finish times, samples and outputs). The loader reads the result tables directly inside that folder, not in subfolders. A folder without `manifest.json` is skipped.
  * `variant-call`: the pipeline's publish folder has this layout (`manifest.json`, `samples.tsv`, `variants.tsv`). That pipeline is on branch `variant-calling-integration` and is not on `main` yet. Its `manifest.json` makes its own `run_id` (time plus a random suffix), not the web app's run number.
  * `chip-gr`: `run_pipeline.sh` writes its tables into subfolders of `out/` (`consensus/`, `stats/`, `annotation/`, `signal/`, `motifs/`) and does not write a `manifest.json` yet, so loading `out/` directly is skipped for now. Loading the pipeline's real output is tracked in SCRUM3-45.
* **Re-running is safe:** a run whose `run_id` is already in the database is skipped. Each run is loaded in its own transaction, so a failed load leaves nothing half-written; the error is printed and the folders after it are not loaded. Metadata sample rows are updated in place (`ON CONFLICT ... DO UPDATE`).

### 3. Query Results in Python
```python
from db.queries.chip_gr_results import get_chip_gr_differential_binding, get_chip_gr_motifs
from db.queries.run_history import list_run_history, get_run_summary
from db.queries.variant_call_results import get_variant_call_summary, get_variant_call_variants

runs = list_run_history("chip_gr.db", pipeline_name="chip-gr")

sig_sites = get_chip_gr_differential_binding(
    db_path="chip_gr.db",
    run_id="<run_id>",
    significant_only=True,
)
```

## Schema Overview

| Table | Purpose |
| :--- | :--- |
| `pipelines` | Registered pipeline names, versions, and implementations (`nextflow`, `snakemake`, `bash`) |
| `runs` | Run execution metadata (`run_id`, `pipeline_id`, timestamps, `exit_status`, `platform`, `executor`, `samplesheet`, `reference`, `folder`) |
| `samples` | Biological sample metadata (`sample_id`, `sex`, `population`, pedigree, `phenotype`) |
| `run_samples` | Per-run sample assignments, experimental conditions (e.g., `dex_0min`, `dex_15min`), and `library_type` |
| `variants` | Variant calls (`chrom`, `pos`, `ref`, `alt`, `qual`, `filter`) for `variant-call` runs |
| `outputs` | Tracked output file paths and `sha256` checksums per run |
| `chip_peaks` | Consensus ChIP-seq peaks (`chrom`, `start`, `end`, `q_value`, `signal_value`, `is_consensus`, `sample_count`) |
| `chip_peak_annotations` | Peak-to-nearest-gene annotations (`feature_id`, `gene_symbol`, `tss_distance`, `within_50kb_tss`, `is_gr_target`, `is_gapdh_control`) |
| `chip_differential_binding` | Differential binding statistics (`base_mean`, `log2_fold_change`, `fold_change`, `pvalue`, `padj`, `is_significant`) |
| `chip_signal_pca` | Replicate PCA coordinates, variance explained, `mean_gained_peak_signal`, and `mean_tss_signal` |
| `chip_motifs` | Enriched DNA sequence motifs (`consensus`, `alt_name`, `log_evalue`, `evalue`, `rank`) |

## Keys and Relationships

Every result table has `run_id` as a foreign key to `runs`, so each result belongs to exactly one run. `pipelines` has `UNIQUE (name, version, implementation)`, and `runs.pipeline_id` points to it.

```mermaid
erDiagram
    pipelines ||--o{ runs : "pipeline_id"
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
```

| Table | Primary key | Foreign keys |
| :--- | :--- | :--- |
| `pipelines` | `pipeline_id` | - |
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

## Pipeline Input File Mappings & Rules

* **`variant-call` (`1.0.0`, `nextflow` / `snakemake`):** Ingests called variants from `variants.tsv` (`chrom`, `pos`, `ref`, `alt`, `qual`, `filter`) into `variants`, records output file paths and `sha256` checksums from `manifest.json` in `outputs`, and links run/sample execution metadata across `runs`, `samples`, and `run_samples`.
* **`consensus_peaks.bed` (`chip_peaks`):** Read by column position (`chrom`, `start`, `end`, `peak_id`, number of IPs). A header line, if present, is skipped. The number of IPs is stored as `sample_count`, and `is_consensus` is 1 when it is 2 or more (or missing). BED has no q-value or signal, so `q_value` and `signal_value` stay `NULL`.
* **`nearest_genes.tsv` (`chip_peak_annotations`):** One row per peak with its nearest gene by TSS. `within_50kb_tss` is 1 when that TSS is within 50 kb. `is_gr_target` is 1 when the nearest gene is in `GR_TARGETS` in `load.py`, and `is_gapdh_control` when it is GAPDH. This is the nearest-TSS rule; the team is still choosing the named-gene rule (SCRUM3-62), and these columns will follow that decision.
* **`de_results_annotated.tsv` (`chip_differential_binding`):** Read first; if it is missing, `de_results.tsv`, then `differential_binding.tsv`. `gene_symbol` comes from its `gene_name` column (the peak ID when there is none). `is_significant` follows the pipeline's `status` column: `gained` or `lost` with `padj < 0.05` is 1, and `no_padj` or a missing `padj` is always 0. If a table has no `status` column, the loader applies the same rule as the pipeline: `padj < 0.05` and a fold change above 1.5 or below 1/1.5.
* **Differential Significance (`significant_only=True`):** Returns rows with `padj < 0.05` and either gained (`fold_change > 1.5`) or lost (`fold_change < 1/1.5`) binding, the same cutoffs as `differential_binding.py`.
* **`ip_scaling_pca.tsv`, `pca_variance.tsv`, & `gained_signal_profile.tsv` (`chip_signal_pca`):** One row per IP with its PC1/PC2 coordinates and the variance each explains. `mean_gained_peak_signal` is that IP's average signal across the profile in `gained_signal_profile.tsv` (written by `average_signal.py`). `mean_tss_signal` stays `NULL` until a TSS profile is generated. Library sizes and size factors are not stored in the database; they stay in the pipeline's `library_sizes.tsv` and `size_factors.tsv`.
* **`motifs.tsv` (`chip_motifs`):** The pipeline's SEA output (`motifs/motifs.tsv`, SCRUM3-24), with columns `rank`, `motif_id`, `motif_alt_id`, `consensus`, `log_evalue`. `motif_alt_id` (e.g. `NR3C1`) is stored as `alt_name`. The pipeline writes only the log E-value, so `evalue` stays `NULL`.

## Known Limitations

These are tracked in Jira and will change this module:
* **ChIP-seq output can't be loaded yet:** the loader needs `manifest.json` and tables at the top of the folder, which `run_pipeline.sh` doesn't give (SCRUM3-45).
* **The web app doesn't read this database yet:** `web/db.py` keeps its own run records until it is switched over (SCRUM3-45).
* **A run can only be stored once it has finished:** `runs.finished_at` and `runs.exit_status` are `NOT NULL`, and there is no column for a run's settings (for example the 4 December `min_ips` setting).
* **No per-sample QC table:** read counts and peaks per IP stay in the pipeline's `qc_summary.tsv`.
* **Named genes** use the nearest-gene rule until SCRUM3-62 decides the rule.
* **Missing sample details get variant-call defaults:** a sample with no `condition` gets `unaffected`, and one with no `library_type` gets `paired`.

## Running Tests

Run the test suite from the repository root (CI runs the same commands). The web tests need the web app's packages:

```bash
pip install -r web/requirements.txt
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

`tests/test_db_integrity.py` checks the foreign keys and unique constraints, that registering a pipeline version twice is harmless, that loading a run twice is skipped, and that a missing `padj` is never significant.
