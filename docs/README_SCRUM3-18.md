# SCRUM3-18: Nearest gene for each consensus peak

`bin/nearest_gene.py` finds each consensus peak's nearest gene by the nearest
transcription start site (TSS) in the GENCODE annotation (request, step 9).

## Run it
```bash
python3 bin/nearest_gene.py \
  --peaks results/consensus_peaks.bed \
  --gtf <GENCODE 50 basic annotation .gtf.gz> \
  --de-results results/de_results.tsv \
  --outdir results
```

## Inputs
- `consensus_peaks.bed` from SCRUM3-13
- GENCODE annotation: every transcript's TSS is used (start on + strand, end on - strand)
- `de_results.tsv` from SCRUM3-14 (optional)

## Outputs
- `nearest_genes.tsv`: peak_id, chrom, start, end, gene_id, gene_name, gene_type, tss, distance_to_tss
- `de_results_annotated.tsv`: de_results.tsv plus gene_id, gene_name, distance_to_tss, joined by peak_id

## Distance
0 if the TSS is inside the peak; otherwise bases from the nearest peak edge to the TSS.
Negative = peak upstream of the gene's TSS, positive = downstream (same as `bedtools closest -D b`).

## Tested
On the smoke data (Explorer): 67 consensus peaks annotated with region.gtf.gz;
20 within 1 kb of a TSS. Nearest genes include PER1 (+306 bp), ANGPTL4 (-7,120 bp)
and DUSP1 (TSS inside the peak). FKBP5 is absent from the test annotation, as the request notes.

## Note
All GENCODE genes are used, as the request says, so the nearest gene is often a
pseudogene, an antisense RNA or an unnamed RNA gene. Reporting the nearest
protein-coding gene as well is a possible later addition.
