#!/usr/bin/env bash
set -euo pipefail

PIPE_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)

log() {
    printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*" >&2
}

die() {
    log "ERROR: $*"
    exit 65
}

REF=${REF:-/courses/BINF6610.202710/data/refs/grch38-1000g/GRCh38_full_analysis_set_plus_decoy_hla.fa}
REGION=${REGION:-chr20:1-10000000}
THREADS=${THREADS:-1}

setup_dirs() {
    QC="${OUT}/qc_raw"
    TRIM="${OUT}/trim"
    ALIGN="${OUT}/align"
    GVCF="${OUT}/gvcf"
    COHORT="${OUT}/cohort"
    REPORT="${OUT}/report"
    RESULTS="${OUT}/results"
    LOG="${OUT}/logs"

    mkdir -p "$QC" "$TRIM" "$ALIGN" "$GVCF" "$COHORT" "$REPORT" "$RESULTS" "$LOG"
}


rows() {
    local sheet=$1 only=${2:-}

    awk -F, -v want="$only" '
        BEGIN {
            n = split("sample_id condition replicate library_type r1_fastq r2_fastq", need, " ")
        }

        NR == 1 {
            for (i = 1; i <= NF; i++)
                col[$i] = i

            for (i = 1; i <= n; i++) {
                if (!(need[i] in col)) {
                    print "samplesheet has no column named " need[i] > "/dev/stderr"
                    exit 65
                }
            }

            next
        }

        want != "" && $col["sample_id"] != want {
            next
        }

        {
            print $col["sample_id"] "," \
                  $col["condition"] "," \
                  $col["replicate"] "," \
                  $col["library_type"] "," \
                  $col["r1_fastq"] "," \
                  $col["r2_fastq"]
        }
    ' "$sheet"
}
