#!/usr/bin/env bash
set -euo pipefail

# STAGE 3 — align reads with BWA-MEM
stage_align() {
    local id cond rep lt r1 r2
    local trim_r1 trim_r2 sam_out read_group

    log "running BWA-MEM alignment"

    while IFS=, read -r id cond rep lt r1 r2; do

        trim_r1="$TRIM/${id}_R1.fastq.gz"
        sam_out="$ALIGN/${id}.sam"

        read_group="@RG\tID:${id}\tSM:${id}"

        if [[ "$lt" == "paired" ]]; then
            trim_r2="$TRIM/${id}_R2.fastq.gz"

            log "$id: aligning paired-end reads"

            bwa mem \
                -t "$THREADS" \
        -R "$read_group" \
                "$REF" \
                "$trim_r1" \
                "$trim_r2" \
                > "$sam_out" \
                2> "$LOG/${id}_bwa.log"

        else
            log "$id: aligning single-end reads"

            bwa mem \
                -t "$THREADS" \
        -R "$read_group" \
                "$REF" \
                "$trim_r1" \
                > "$sam_out" \
                2> "$LOG/${id}_bwa.log"
        fi

        if [[ ! -s "$sam_out" ]]; then
            log "ERROR: $id: BWA-MEM produced no alignment file"
            return 1
        fi

    local records
    records=$(samtools view -c "$sam_out")

    if (( records == 0 )); then
            log "ERROR: $id: BWA-MEM produced no alignment records"
            return 1
    fi

    log "$id: alignment complete - $records alignment records"

    done < <(rows "$SHEET" "${SAMPLE:-}")

    log "alignment complete"
}
