#!/usr/bin/env bash
set -euo pipefail

# variant-calling pipeline
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

# positional arguments
SHEET=${1:?usage: run_pipeline.sh <samplesheet.csv> <outdir> [last-stage]}
OUT=${2:?usage: run_pipeline.sh <samplesheet.csv> <outdir> [last-stage]}
LAST=${3:-publish}
FIRST=${4:-validate}

source "${HERE}/lib/common.sh"
setup_dirs

# execution order - directory set up
STAGES=(validate qc_raw trim align postprocess quantify merge analyze qc_report publish)

# STAGE 0
source "${HERE}/stages/00_validate.sh"


# STAGE 1
source "${HERE}/stages/01_qc_raw.sh"

# STAGE 2
source "${HERE}/stages/02_trim.sh"

# STAGE 3
source "${HERE}/stages/03_align.sh"

# STAGE 4
source "${HERE}/stages/04_postprocess.sh"


# STAGE 5
source "${HERE}/stages/05_quantify.sh"

# STAGE 6
source "${HERE}/stages/06_merge.sh"

# STAGE 7
source "${HERE}/stages/07_analyze.sh"

# STAGE 8
source "${HERE}/stages/08_qc_report.sh"

# STAGE 9
source "${HERE}/stages/09_publish.sh"



# Run stages in order and stop at LAST
started=0

for stage in "${STAGES[@]}"; do
    if [[ "$stage" == "$FIRST" ]]; then
        started=1
    fi

    (( started )) || continue

    "stage_${stage}"

    [[ "$stage" == "$LAST" ]] && break
done
