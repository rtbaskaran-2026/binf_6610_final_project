#!/usr/bin/env bash
set -euo pipefail

# STAGE 2 - trimming with fastp
stage_trim() {
    local id cond rep lt r1 r2
    local r1_out r2_out lines

    log "running adapter and quality trimming"

    while IFS=, read -r id cond rep lt r1 r2; do

        r1_out="$TRIM/${id}_R1.fastq.gz"

        if [[ "$lt" == "paired" ]]; then
            r2_out="$TRIM/${id}_R2.fastq.gz"

            log "$id: trimming paired-end reads"

            fastp \
                -i "$r1" \
                -I "$r2" \
                -o "$r1_out" \
                -O "$r2_out" \
                -j "$LOG/${id}_fastp.json" \
                -h "$LOG/${id}_fastp.html" \
                2> "$LOG/${id}_fastp.log"

            if [[ ! -s "$r2_out" ]]; then
                log "ERROR: $id: no trimmed R2 output produced"
                return 1
            fi

        else
            log "$id: trimming single-end reads"

            fastp \
                -i "$r1" \
                -o "$r1_out" \
                -j "$LOG/${id}_fastp.json" \
                -h "$LOG/${id}_fastp.html" \
                2> "$LOG/${id}_fastp.log"
        fi

        if [[ ! -s "$r1_out" ]]; then
            log "ERROR: $id: no trimmed R1 output produced"
            return 1
        fi

        lines=$(gzip -dc "$r1_out" | wc -l)

        if (( lines == 0 )); then
            log "ERROR: $id: no reads survived trimming"
            return 1
        fi

        log "$id: trimming complete - $((lines / 4)) reads survived"

    done < <(rows "$SHEET" "${SAMPLE:-}")

    log "trimming complete"
}
