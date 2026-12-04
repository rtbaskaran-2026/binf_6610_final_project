#!/usr/bin/env bash
set -euo pipefail

# Stage 1 - quality control (raw-reads)
stage_qc_raw() {
    local id cond rep lt r1 r2

    log "running raw-read QC"

    while IFS=, read -r id cond rep lt r1 r2; do
        log "$id: running FastQC on R1"

        fastqc \
            -o "$QC" \
            "$r1" \
            2> "$LOG/${id}_fastqc.log"
        local r1_base
        r1_base=$(basename "$r1" .fastq.gz)

        if [[ ! -s "$QC/${r1_base}_fastqc.zip" ]]; then
           log "ERROR: $id: FastQC produced no report for R1"
           return 1
        fi

        if [[ "$lt" == "paired" ]]; then
            log "$id: running FastQC on R2"

            fastqc \
                -o "$QC" \
                "$r2" \
                2>> "$LOG/${id}_fastqc.log"

            local r2_base
            r2_base=$(basename "$r2" .fastq.gz)

            if [[ ! -s "$QC/${r2_base}_fastqc.zip" ]]; then
                log "ERROR: $id: FastQC produced no report for R2"
                return 1
            fi
        fi

    done < <(rows "$SHEET" "${SAMPLE:-}")

    log "raw-reads QC complete"
}
