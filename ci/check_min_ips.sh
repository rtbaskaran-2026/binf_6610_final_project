#!/usr/bin/env bash
# check_min_ips.sh <default run outdir> <threshold run outdir> <threshold>
# Checks that --min-ips changed the consensus peaks exactly as it should (SCRUM3-67):
#   1. every consensus peak of the default run was called in >= 2 IPs (the default),
#   2. every consensus peak of the threshold run was called in >= <threshold> IPs,
#   3. the threshold run keeps exactly the default run's peaks with n_ips >= <threshold>,
#      so the setting reached consensus_counts.py and nothing else changed the peaks,
#   4. counts.tsv has one row per consensus peak in both runs.
set -euo pipefail
DEF="$1" THR="$2" N="$3"
bed() { echo "$1/consensus/consensus_peaks.bed"; }   # chrom start end peak_id n_ips, no header

below() { awk -F'\t' -v n="$2" '$5 < n' "$(bed "$1")" | wc -l; }
[ "$(below "$DEF" 2)" -eq 0 ] || { echo "default run: peaks called in < 2 IPs"; exit 1; }
[ "$(below "$THR" "$N")" -eq 0 ] || { echo "threshold run: peaks called in < $N IPs"; exit 1; }

n_def=$(wc -l < "$(bed "$DEF")")
n_thr=$(wc -l < "$(bed "$THR")")
expected=$(awk -F'\t' -v n="$N" '$5 >= n' "$(bed "$DEF")" | wc -l)
echo "consensus peaks: default (>= 2 IPs) $n_def, --min-ips $N $n_thr, expected $expected"
[ "$n_thr" -gt 0 ] || { echo "--min-ips $N kept no peaks"; exit 1; }
[ "$n_thr" -eq "$expected" ] || { echo "--min-ips $N should keep $expected peaks"; exit 1; }
# Same regions, ignoring the peak_id numbering.
diff <(awk -F'\t' -v n="$N" '$5 >= n {print $1, $2, $3, $5}' "$(bed "$DEF")") \
     <(awk -F'\t' '{print $1, $2, $3, $5}' "$(bed "$THR")") \
  || { echo "--min-ips $N kept different regions than expected"; exit 1; }

for d in "$DEF" "$THR"; do
  rows=$(( $(wc -l < "$d/consensus/counts.tsv") - 1 ))
  peaks=$(wc -l < "$(bed "$d")")
  [ "$rows" -eq "$peaks" ] || { echo "$d: counts.tsv has $rows rows for $peaks peaks"; exit 1; }
done
echo "OK: --min-ips $N keeps exactly the peaks called in >= $N IPs"
