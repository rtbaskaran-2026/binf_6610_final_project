#!/usr/bin/env bash
#=============================================================================
# run_sample.sh — stages 0 to 5, for ONE sample.
#
#   bash run_sample.sh <samplesheet.csv> <outdir> <sample_id> [last-stage]
#
# This is what a Slurm array task runs.
#=============================================================================

set -euo pipefail

HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

SHEET=${1:?usage: run_sample.sh <samplesheet.csv> <outdir> <sample_id> [last-stage]}
OUT=${2:?usage: run_sample.sh <samplesheet.csv> <outdir> <sample_id> [last-stage]}
SAMPLE=${3:?usage: run_sample.sh <samplesheet.csv> <outdir> <sample_id> [last-stage]}
LAST=${4:-quantify}

source "${HERE}/lib/common.sh"
setup_dirs

for f in "${HERE}"/stages/*.sh; do
    source "$f"
done

# Make sure the requested sample exists.
[[ -n "$(rows "$SHEET" "$SAMPLE")" ]] || die "no sample '${SAMPLE}' in ${SHEET}"

# A single-sample job may only run stages 0–5.
PER_SAMPLE=(validate qc_raw trim align postprocess quantify)

known=0
for stage in "${PER_SAMPLE[@]}"; do
    [[ "$stage" == "$LAST" ]] && known=1
done

(( known )) || die "run_sample.sh stops at quantify; '${LAST}' needs the whole cohort"

n=0
for stage in "${PER_SAMPLE[@]}"; do
    log "===== ${SAMPLE} · stage ${n} : ${stage} ====="
    "stage_${stage}"
    [[ "$stage" == "$LAST" ]] && break
    n=$(( n + 1 ))
done

log "${SAMPLE}: done"
