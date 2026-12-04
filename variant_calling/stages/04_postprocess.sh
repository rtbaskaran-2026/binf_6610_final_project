#!/usr/bin/env bash
set -euo pipefail

# STAGE 4
stage_postprocess() {
    local id cond rep lt r1 r2
    local sam_in sorted_bam dedup_bam metrics bai

    log "running alignment post-processing"

    while IFS=, read -r id cond rep lt r1 r2; do

        sam_in="$ALIGN/${id}.sam"
        sorted_bam="$ALIGN/${id}.sorted.bam"
        dedup_bam="$ALIGN/${id}.dedup.bam"
        metrics="$LOG/${id}_dup_metrics.txt"
        bai="${dedup_bam}.bai"

        # sort
        log "$id: sorting alignment"

        samtools sort \
            -@ "$THREADS" \
            -T "${TMPDIR:-/tmp}/sort_${id}" \
        -o "$sorted_bam" \
            "$sam_in" \
            2> "$LOG/${id}_sort.log"

        if [[ ! -s "$sorted_bam" ]]; then
            log "ERROR: $id: samtools sort produced no BAM file"
            return 1
        fi

        # mark duplicate reads
        log "$id: marking duplicates"

        gatk MarkDuplicates \
            -I "$sorted_bam" \
            -O "$dedup_bam" \
            -M "$metrics" \
            2> "$LOG/${id}_markduplicates.log"

        if [[ ! -s "$dedup_bam" ]]; then
            log "ERROR: $id: GATK MarkDuplicates produced no BAM file"
            return 1
        fi

        if [[ ! -s "$metrics" ]]; then
            log "ERROR: $id: GATK MarkDuplicates produced no metrics file"
            return 1
        fi

        # index the final duplicate-marked BAM
        log "$id: indexing duplicate-marked BAM"

        samtools index \
            "$dedup_bam" \
            2> "$LOG/${id}_index.log"

        if [[ ! -s "$bai" ]]; then
            log "ERROR: $id: samtools index produced no BAM index"
            return 1
        fi

        # alignment summary for QC
        samtools flagstat \
            "$dedup_bam" \
            > "$LOG/${id}_flagstat.txt"

        if [[ ! -s "$LOG/${id}_flagstat.txt" ]]; then
            log "ERROR: $id: samtools flagstat produced no report"
            return 1
        fi

        log "$id: post-processing complete"

    done < <(rows "$SHEET" "${SAMPLE:-}")

    log "alignment post-processing complete"
}
