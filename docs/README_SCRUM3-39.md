# SCRUM3-39: all ChIP-seq stages in one workflow

`bin/run_pipeline.sh` runs every stage, in one container and as one AWS Batch job. Inputs,
settings and the output location are options (and, on Batch, job parameters with defaults).

## Run it
Smoke data, as CI runs it (every stage must run, or `--strict` fails the run):

    bash bin/run_pipeline.sh --input tests/smoke --output out --workdir /tmp/work \
      --fasta tests/smoke/ref/region.fa.gz --gtf tests/smoke/ref/region.gtf.gz \
      --motifs tests/smoke/ref/motifs.meme --genome-size 1700000 --threads 2 --strict

Full data: give `--index-archive s3://genome-idx/bt/GRCh38_noalt_as.zip` for the alignment and still
give `--fasta` (the GRCh38 sequence is needed for the motif sequences), plus `--genome-size hs`.

| Option | Batch parameter | Default | Used by |
|---|---|---|---|
| `--input` | `input` | (required) | folder or `s3://` prefix with `samplesheet.csv` and the FASTQs |
| `--output` | `output` | (required) | results folder or `s3://` prefix |
| `--fasta` | `fasta` | none | index build (smoke), pooled-peak sequences |
| `--index-archive` | `index_archive` | public GRCh38 no-alt zip | bowtie2 alignment |
| `--gtf` | `gtf` | none | nearest gene |
| `--motifs` | `motifs` | none | SEA (JASPAR, MEME format) |
| `--genome-size` | `genome_size` | `hs` | MACS3 (smoke: `1700000`) |
| `--threads` | `threads` | 4 on Batch, 2 locally | all multi-threaded tools |
| `--min-ips` | `min_ips` | 2 | consensus peaks: keep regions called in at least this many IPs (1 to 6; added in 1.1.0) |

## Stages and outputs
| Stage | Script (ticket) | Output in `<output>/` |
|---|---|---|
| Samplesheet check | `validate_samplesheet.py` (SCRUM3-8) | (fails the run on a bad sheet) |
| FastQC + fastp | `preprocess.py` (SCRUM3-8) | `preprocessing/` |
| bowtie2 | `align.py` (SCRUM3-9) | `alignment/` |
| sort, duplicates, filter | `filter_alignments.py` (SCRUM3-9) | `filtered/bam/`, `filtered/alignment_stats.tsv` |
| Coverage tracks (CPM) | `coverage_tracks.py` (SCRUM3-20) | `coverage/<sample>.bw` |
| MACS3 per IP | `call_peaks.py` (SCRUM3-12) | `peaks/`, `peaks/peak_counts.tsv` |
| Consensus peaks + counts | `consensus_counts.py` (SCRUM3-13) | `consensus/consensus_peaks.bed`, `counts.tsv`, `library_sizes.tsv` |
| PyDESeq2 | `differential_binding.py` (SCRUM3-14) | `stats/de_results.tsv`, `size_factors.tsv` |
| Nearest gene | `nearest_gene.py` (SCRUM3-18) | `annotation/nearest_genes.tsv`, `de_results_annotated.tsv` |
| PCA + table checks | `pca_ips.py`, `validate_stat_tables.py` (SCRUM3-17) | `stats/ip_scaling_pca.tsv` |
| Signal at gained peaks | `average_signal.py` (SCRUM3-21) | `signal/gained_peaks.bed`, `gained_signal_profile.tsv`, `gained_profile.png` (none when no peak is gained) |
| Pooled 15-min peaks, top 500 summits | `pooled_peak_calling.py` (SCRUM3-23) | `pooled/pooled_dex15_peaks.narrowPeak`, `top_peaks_sequences.fa` |
| SEA motifs | `sea_motif_enrichment.py` (SCRUM3-24) | `motifs/motifs.tsv` (header only when no motif passes or no pooled peak is called) |
| QC summary + MultiQC | `qc_summary.py` (SCRUM3-25) | `multiqc/multiqc_report.html` |

Until `qc_summary.py` (PR for SCRUM3-25) is merged, the last stage runs MultiQC directly; once it is
merged, it also writes `multiqc/qc_summary.tsv`.

## Verified
Smoke run in the container with `--strict`: every stage ran, CI's output checks pass
(12 coverage tracks, 67 consensus peaks, all 67 gained, 82 pooled peaks), and SEA's top motifs are
NR3C2, NR3C1 and AR, the glucocorticoid-receptor family. The smoke data are built around strong GR
peaks, so this checks that the pipeline runs, not the analysis.
