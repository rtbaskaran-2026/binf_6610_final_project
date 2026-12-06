# SCRUM3-25: QC summary table and MultiQC

`qc_summary.py` merges `alignment_stats.tsv` (SCRUM3-9) and `peak_counts.tsv`
(SCRUM3-12) into one per-sample QC table, then runs MultiQC on the
pipeline's logs.

## Usage

    python3 qc_summary.py <alignment_stats.tsv> <peak_counts.tsv> <logs_dir> <outdir>

## Output

- `qc_summary.tsv` — one row per sample: sample_id, condition, assay,
  input_reads, aligned_reads, duplicate_reads, kept_reads, peak_count
- `{outdir}/multiqc_report.html` — the MultiQC report

## Note on `peak_count`

Input samples show a **blank** `peak_count`, not zero. Peaks are only
called for IP samples against their matched input (MACS3 is never run
on an input sample itself), so there is no peak count to report for
inputs -- this is expected, not missing data.
