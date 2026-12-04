#!/usr/bin/env bash
set -euo pipefail

# STAGE 7 — filter cohort variants
stage_analyze() {
    local cohort_vcf filtered_vcf

    cohort_vcf="$COHORT/cohort.vcf.gz"
    filtered_vcf="$COHORT/cohort.filtered.vcf.gz"

    log "running hard filtering"

    gatk VariantFiltration \
        -R "$REF" \
        -V "$cohort_vcf" \
        -O "$filtered_vcf" \
        --filter-expression "QD < 2.0" \
        --filter-name "LowQD" \
        2> "$LOG/variantfiltration.log"

    if [[ ! -s "$filtered_vcf" ]]; then
        log "ERROR: VariantFiltration produced no filtered VCF"
        return 1
    fi

    if [[ ! -s "${filtered_vcf}.tbi" ]]; then
        log "ERROR: VariantFiltration produced no filtered VCF index"
        return 1
    fi

    log "hard filtering complete"
}
