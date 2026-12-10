# SCRUM3-49: Gained GR sites near the named genes

`bin/named_genes.py` answers the request's question (section 5): *is there a site that gains GR
within 50 kb of a gene that we name?* The named genes are FKBP5, TSC22D3, PER1, DUSP1, ZBTB16,
KLF9, ERRFI1, SGK1 and ANGPTL4, with GAPDH as the control that should not respond.

Unlike the nearest-gene table (SCRUM3-18), it counts every gained site near each named gene,
whatever that site's nearest gene is.

## Run it
```bash
python bin/named_genes.py \
  --de-results out/stats/de_results.tsv \
  --gtf <GENCODE annotation .gtf.gz> \
  --outdir out/annotation
```

## Output
`named_genes.tsv`, one row per named gene: gene, role (induced / control), in_annotation,
chrom, gene_start, gene_end, strand, gained_sites_within_window, closest_peak,
distance_to_gene, distance_to_tss, closest_log2FoldChange, closest_padj.

## Settings
- `--window 50000`: the 50 kb in the request
- `--measure gene` (default) or `tss`: measure the 50 kb from the whole gene or from its start.
  The team's choice goes in the decision record (SCRUM3-62).

Genes missing from the annotation get `in_annotation = False` (e.g. FKBP5 in the smoke annotation).

## Result on the full data (Explorer, 9 Dec)
Run on the full-data results (11,678 gained sites) with the GENCODE v50 annotation,
50 kb measured from the whole gene:

| Gene | Role | Gained sites within 50 kb | Closest peak | From the gene | From the TSS |
|---|---|---|---|---|---|
| FKBP5 | induced | 7 | peak_09047 | 0 | 1,378 |
| TSC22D3 | induced | 8 | peak_11597 | 0 | 58,780 |
| PER1 | induced | 2 | peak_04103 | 0 | 1,598 |
| DUSP1 | induced | 8 | peak_08817 | 0 | 0 |
| ZBTB16 | induced | 7 | peak_02102 | 0 | 104,427 |
| KLF9 | induced | 3 | peak_10977 | 4,195 | 4,195 |
| ERRFI1 | induced | 7 | peak_00014 | 0 | 20,736 |
| SGK1 | induced | 3 | peak_09329 | 0 | 141,950 |
| ANGPTL4 | induced | 4 | peak_04924 | 0 | 10,994 |
| GAPDH | control | 0 | – | – | – |

All 9 induced genes have gained sites within 50 kb, and the control GAPDH has none.
These counts match the full-run check (SCRUM3-42).

Note for SCRUM3-62: TSC22D3, ZBTB16 and SGK1 have their closest gained site inside the gene but
more than 50 kb from its start, so measuring from the TSS alone would miss them there
(their other sites may still fall within 50 kb of the TSS).
