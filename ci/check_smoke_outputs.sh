#!/usr/bin/env bash
# check_smoke_outputs.sh <outdir> <samplesheet>: every stage of a smoke run wrote its outputs.
set -euo pipefail
OUT="$1" SHEET="$2"

for f in preprocessing/fastp/dex0_ip_r1.json \
         filtered/alignment_stats.tsv peaks/peak_counts.tsv \
         consensus/consensus_peaks.bed consensus/counts.tsv consensus/library_sizes.tsv \
         stats/de_results.tsv stats/size_factors.tsv stats/ip_scaling_pca.tsv \
         annotation/nearest_genes.tsv annotation/de_results_annotated.tsv \
         pooled/pooled_dex15_peaks.narrowPeak pooled/top_peaks_sequences.fa \
         motifs/motifs.tsv multiqc/multiqc_report.html; do
  test -s "$OUT/$f" || { echo "missing $OUT/$f"; exit 1; }
done

# One coverage track per sample in the samplesheet.
samples=$(( $(wc -l < "$SHEET") - 1 ))
tracks=$(ls "$OUT"/coverage/*.bw | wc -l)
echo "coverage tracks: $tracks of $samples"
[ "$tracks" -eq "$samples" ] || { echo "expected $samples coverage tracks"; exit 1; }

# The signal profile exists whenever PyDESeq2 found gained peaks.
gained=$(awk -F'\t' 'NR==1{for(i=1;i<=NF;i++) if($i=="status") c=i; next} $c=="gained"' "$OUT/stats/de_results.tsv" | wc -l)
echo "gained peaks: $gained"
if [ "$gained" -gt 0 ]; then
  for f in signal/gained_peaks.bed signal/gained_signal_profile.tsv signal/gained_profile.png; do
    test -s "$OUT/$f" || { echo "missing $OUT/$f"; exit 1; }
  done
fi
echo "top motifs:"; head -4 "$OUT/motifs/motifs.tsv"
echo "OK: all stage outputs in $OUT"
