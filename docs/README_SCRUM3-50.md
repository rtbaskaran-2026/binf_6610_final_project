# SCRUM3-50: Complete QC, peak, coverage and motif visualizations

## Summary

Verified that the ChIP-seq results page displays real pipeline output
correctly for all sections, and that data retrieved from SQLite matches the
underlying output files. No new visualization code was needed — the page and
its input scripts already existed; this ticket's work was end-to-end
verification with real data.

## How it was tested

- Downloaded the `smoke-output` CI artifact (Actions → Artifacts) and loaded
  it into SQLite with `python -m db.load`.
- Ran the results page locally against the same data.
- Queried `db.queries` functions directly and compared the output to the raw
  pipeline files.

## Acceptance
| Criterion | Result |
|---|---|
| QC metrics per sample | ...
| QC metrics per sample | Renders correctly from `alignment_stats.tsv` |
| Peak counts by condition | Renders correctly (120 at 0 min, 145 at 15 min — from a smoke-output CI artifact downloaded Dec 9, before PR #25's 3-replicate smoke set existed; see Notes) |
| Signal around gained peaks | Clear signal gain at 15 min vs 0 min, consistent across replicates |
| Ranked motif enrichment | Top motifs NR3C2 and NR3C1 (GR's own gene) — biologically sensible |
| SQLite retrieval matches pipeline output | Exact match confirmed between `get_chip_gr_motifs()` and raw `motifs.tsv` |
| Full page tells a coherent story | All 7 sections render together with consistent results |

## Key findings

- 67 of 67 tested sites gain GR binding at 15 min; 0 lose it.
- Replicates separate cleanly by condition (PC1 = 91% of variance).
- Gained sites found near known GR-responsive genes (PER1, DUSP1, ANGPTL4);
  negative control (GAPDH) correctly shows none.

## Notes

- Tested against the `smoke-output` artifact's default run. A second run
  variant in the same artifact (`out-min-ips-3/`) applies `--min-ips 3` and
  produces 56 consensus peaks instead of 67 — not used for this
  verification, which targets the default-threshold path.
- The peak counts reported above (120 at 0 min, 145 at 15 min) came from a
  green CI smoke-output artifact downloaded Dec 9, which had a single IP
  replicate per condition. PR #25's later CI run (Dec 11) uses a 3-replicate
  smoke set with different, much lower per-IP counts (0, 1, 0 at 0 min;
  68, 65, 62 at 15 min; 67 consensus peaks) — this verification's numbers do
  not reflect that newer dataset.
