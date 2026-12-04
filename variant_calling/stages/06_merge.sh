#!/usr/bin/env bash
set -euo pipefail

# STAGE 6 — merge per-sample GVCFs and perform joint genotyping
stage_merge() {
    local id cond rep lt r1 r2
    local sample_map workspace cohort_vcf

    sample_map="$COHORT/sample_map.txt"
    workspace="${TMPDIR:-/tmp}/genomicsdb"
    cohort_vcf="$COHORT/cohort.vcf.gz"

    log "running joint genotyping"

    # build sample-to-GVCF map from the samplesheet
    : > "$sample_map"

    while IFS=, read -r id cond rep lt r1 r2; do
        printf '%s\t%s\n' "$id" "$GVCF/${id}.g.vcf.gz" >> "$sample_map"
    done < <(rows "$SHEET")

    if [[ ! -s "$sample_map" ]]; then
        log "ERROR: sample map is empty"
        return 1
    fi

    # remove an old workspace before creating a new one
    rm -rf "$workspace"

    log "importing sample GVCFs into GenomicsDB"

    gatk GenomicsDBImport \
        --sample-name-map "$sample_map" \
        --genomicsdb-workspace-path "$workspace" \
        -L "$REGION" \
        2> "$LOG/genomicsdbimport.log"

    if [[ ! -d "$workspace" ]]; then
        log "ERROR: GenomicsDBImport produced no workspace"
        return 1
    fi

    log "jointly genotyping cohort"

    gatk GenotypeGVCFs \
        -R "$REF" \
        -V "gendb://$workspace" \
        -O "$cohort_vcf" \
        -L "$REGION" \
        2> "$LOG/genotypegvcfs.log"

    if [[ ! -s "$cohort_vcf" ]]; then
        log "ERROR: GenotypeGVCFs produced no cohort VCF"
        return 1
    fi

    if [[ ! -s "${cohort_vcf}.tbi" ]]; then
        log "ERROR: GenotypeGVCFs produced no cohort VCF index"
        return 1
    fi

    log "joint genotyping complete"
}
