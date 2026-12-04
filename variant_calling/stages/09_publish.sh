#!/usr/bin/env bash
set -euo pipefail

# STAGE 9 — publish final results and manifest

stage_publish() {
    local filtered_vcf variants_tsv manifest

    filtered_vcf="$COHORT/cohort.filtered.vcf.gz"
    variants_tsv="$RESULTS/variants.tsv"
    manifest="$RESULTS/manifest.json"

    log "publishing final results"

    # Write a tidy table from the filtered cohort VCF
    {
        printf 'CHROM\tPOS\tREF\tALT\tQUAL\tFILTER\n'
        bcftools query \
            -f '%CHROM\t%POS\t%REF\t%ALT\t%QUAL\t%FILTER\n' \
            "$filtered_vcf"
    } > "$variants_tsv"

    if [[ ! -s "$variants_tsv" ]]; then
        log "ERROR: variant TSV was not produced"
        return 1
    fi

    # Publish the filtered cohort VCF and record checksum first
    cp "$filtered_vcf" "$RESULTS/cohort.filtered.vcf.gz"

    bcftools view -H "$filtered_vcf" |
        sha256sum | awk '{print $1}' > "$RESULTS/records-sha256.txt"

    # Generate manifest after all published outputs exist
    bash "${HERE}/lib/write_manifest.sh" \
        "$manifest" \
        "$SHEET" \
        "$REF" \
        "$REGION"

    if [[ ! -s "$manifest" ]]; then
        log "ERROR: manifest was not produced"
        return 1
    fi

    log "results in ${RESULTS}:"
    ls -1 "$RESULTS" >&2
}
