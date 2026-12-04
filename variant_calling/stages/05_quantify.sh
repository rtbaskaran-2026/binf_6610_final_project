#!/usr/bin/env bash
set -euo pipefail

# STAGE 5 — call variants per sample with GATK HaplotypeCaller
stage_quantify() {
    local id cond rep lt r1 r2
    local bam_in gvcf_out

    log "running GATK HaplotypeCaller"

    while IFS=, read -r id cond rep lt r1 r2; do

        bam_in="$ALIGN/${id}.dedup.bam"
        gvcf_out="$GVCF/${id}.g.vcf.gz"

        log "$id: calling variants in GVCF mode"

        gatk HaplotypeCaller \
            -R "$REF" \
            -I "$bam_in" \
            -O "$gvcf_out" \
            -L "$REGION" \
            -ERC GVCF \
            2> "$LOG/${id}_haplotypecaller.log"

        if [[ ! -s "$gvcf_out" ]]; then
            log "ERROR: $id: HaplotypeCaller produced no GVCF"
            return 1
        fi

        if [[ ! -s "${gvcf_out}.tbi" ]]; then
            log "ERROR: $id: HaplotypeCaller produced no GVCF index"
            return 1
        fi

        log "$id: GVCF complete"

    done < <(rows "$SHEET" "${SAMPLE:-}")

    log "GVCF calling complete"
}
