# SCRUM3-42: Validate the full ChIP-seq run

## File
- `bin/validate_full_run.py`

## What it checks (from the request)
| Check | Expected | Request |
|---|---|---|
| Peaks per IP | each 15-min IP has thousands of peaks; 0-min IPs almost none | section 1 |
| Gained sites | most tested peaks gain GR | sections 1, 6 |
| Replicates agree | PC1 puts all 0-min IPs on one side, all 15-min IPs on the other | section 5 |
| Named genes | a gained site within 50 kb of FKBP5, TSC22D3, PER1, DUSP1, ZBTB16, KLF9, ERRFI1, SGK1, ANGPTL4; none near GAPDH | section 5 |
| Motif | GR's motif (NR3C1) leads at the 500 strongest summits | section 6 |

Each check prints PASS, FAIL, WARN or SKIP, and the list is saved as
`validation_report.md`, ready to paste into Confluence as validation evidence.
Every input is optional: checks whose input is missing are SKIPped.

## Run it on the full results
After `bin/run_pipeline.sh` (SCRUM3-39) has run on the full data, with its output folder `out/`:
```bash
python3 bin/validate_full_run.py --outdir out/validation \
  --samplesheet <input folder>/samplesheet.csv \
  --peaks-dir   out/peaks \
  --de-results  out/stats/de_results.tsv \
  --pca         out/stats/ip_scaling_pca.tsv \
  --gtf         <GENCODE 50 basic annotation .gtf.gz> \
  --sea         out/motifs/motifs.tsv
```
The motif check reads either SEA's own table (`ID`, `ALT_ID`) or the pipeline's
`motifs.tsv` (`motif_id`, `motif_alt_id`).

## Settings
- `--min-peaks-15min 1000`: "thousands" of peaks per 15-min IP
- `--max-ratio-0min 0.10`: 0-min IPs have at most 10% of the smallest 15-min IP's peaks
- `--min-gained-fraction 0.50`: at least half the tested peaks gain
- `--window 50000`, `--measure gene`: 50 kb measured from the whole gene. Use `--measure tss`
  to measure from the gene's TSS instead. The request does not say which, so record the choice.
- `--motif-top 3`: SEA's order of close motifs can shift (request, section 6), so the check
  passes if a GR-family motif (NR3C1, NR3C2, AR, PGR) is first, or NR3C1 is in the top 3.

## Notes
- On the small test (smoke) data, these checks are not meaningful ("its results are not
  results"), and FKBP5 is missing from the test annotation. Run it on the full data.
- Not checked here: each sample's read QC. That table comes from SCRUM3-25 (MultiQC).
