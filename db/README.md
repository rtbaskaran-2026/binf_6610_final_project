# Database Layer (`db/`)

SQLite persistence, ingestion loader, and query helpers for the `variant-call` and `chip-gr` genomics pipelines in `rtbaskaran-2026/binf_6610_final_project` (`SCRUM3-32-database`).

## Directory Structure

```text
db/
├── __init__.py
├── schema.sql                      # Core SQLite DDL (tables, primary/foreign keys, constraints)
├── seed.sql                        # Seed records for supported pipeline versions
├── load.py                         # CLI and Python API for ingesting run metadata and outputs
└── queries/
    ├── __init__.py
    ├── chip_gr_results.py          # Query helpers for ChIP-seq peaks, annotations, DE, and PCA/signal metrics
    ├── run_history.py              # Query helpers for run records and execution history
    └── variant_call_results.py     # Query helpers for variant calling results
```

Related modules in the repository:
* **Pipeline scripts (`bin/`):** `align.py`, `call_peaks.py`, `consensus_counts.py`, `coverage_tracks.py`, `differential_binding.py`, `filter_alignments.py`, `make_test_bams.py`, `make_test_data.py`, `nearest_gene.py`, `pca_ips.py`, `preprocess.py`, `validate_samplesheet.py`, and `validate_stat_tables.py`
* **Schemas (`schemas/`):** `stat_tables.json`
* **Tests (`tests/`):** `test_db_integrity.py`, `test_validate_samplesheet.py`, and `test_web.py`
* **Web layer (`web/`):** Streamlit/web app modules (`app.py`, `db.py`, `pipelines.py`, `results_data.py`, `storage.py`, `variant_call.py`, `make_demo_results.py`, `make_demo_variant_db.py`, `pages/`, and `assets/`)
* **Docs (`docs/`):** `README_SCRUM3-8.md`, `README_SCRUM3-9.md`, `README_SCRUM3-12.md`, `README_SCRUM3-13.md`, `README_SCRUM3-14.md`, `README_SCRUM3-17.md`, and `README_SCRUM3-18.md`

## Quick Start

### 1. Initialize and Seed the Database
Create a new SQLite database and load the baseline pipeline definitions (`variant-call` `1.0.0` and `chip-gr` `1.0.0`):

```bash
sqlite3 chip_gr.db < db/schema.sql
sqlite3 chip_gr.db < db/seed.sql
```

### 2. Load Pipeline Runs
Use `db/load.py` to ingest sample metadata and one or more pipeline run directories:

```bash
python3 db/load.py chip_gr.db <metadata_path> <run_dir_1> [<run_dir_2> ...]
```

* **Idempotency:** Duplicate `run_id` entries are guarded against, and conflict clauses (`ON CONFLICT`) prevent duplicate row corruption if a load is retried.

### 3. Query Results in Python
```python
from db.queries.chip_gr_results import get_chip_gr_differential_binding
from db.queries.run_history import ...
from db.queries.variant_call_results import ...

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
| `chip_peaks` | Consensus and per-sample ChIP-seq peaks (`chrom`, `start`, `end`, `q_value`, `signal_value`, `is_consensus`, `sample_count`) |
| `chip_peak_annotations` | Peak-to-gene/TSS annotations (`feature_id`, `gene_symbol`, `tss_distance`, `within_50kb_tss`, `is_gr_target`, `is_gapdh_control`) |
| `chip_differential_binding` | Differential binding statistics (`base_mean`, `log2_fold_change`, `fold_change`, `pvalue`, `padj`, `is_significant`) |
| `chip_signal_pca` | Replicate PCA coordinates, variance explained, `mean_gained_peak_signal`, and `mean_tss_signal` |
| `chip_motifs` | Discovered DNA sequence motifs (`consensus`, `alt_name`, `log_evalue`, `evalue`, `rank`) |

## Pipeline Input File Mappings & Rules

* **`variant-call` (`1.0.0`, `nextflow` / `snakemake`):** Ingests called variants (`chrom`, `pos`, `ref`, `alt`, `qual`, `filter`) into `variants`, records output file paths and `sha256` checksums in `outputs`, and links run/sample execution metadata across `runs`, `samples`, and `run_samples`.
* **`consensus_peaks.bed` (`chip_peaks`):** Parsed positionally via `_read_bed_rows()` (headerless BED format).
* **`nearest_genes.tsv` & `de_results_annotated.tsv` (`chip_peak_annotations`, `chip_differential_binding`):** Populates gene/TSS annotations and differential binding metrics. Rows with missing `padj` or `no_padj` are stored with `is_significant = 0`.
* **Differential Significance (`significant_only=True`):** Filters bidirectionally for `padj < 0.05` and either gained (`fold_change > 1.5`) or lost (`fold_change < 1/1.5`) binding.
* **`ip_scaling_pca.tsv`, `pca_variance.tsv`, & `gained_signal_profile.tsv` (`chip_signal_pca`):** Normalization fields (`library_size`, `size_factor`) are kept separate from signal metrics. `mean_gained_peak_signal` is computed per replicate via `_read_profile_means()` from `gained_signal_profile.tsv`, while `mean_tss_signal` remains `NULL` until a TSS profile artifact is generated.
* **Motif output files (`chip_motifs`):** Loads discovered motif records (`consensus`, `alt_name`, `log_evalue`, `evalue`, `rank`) into `chip_motifs` when present in a `chip-gr` run directory.

## Running Tests

Run the test suite from the repository root:

```bash
PYTHONPATH=. python3 -m unittest discover -s tests -v
```