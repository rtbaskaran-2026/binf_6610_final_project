process FILTER {
    container params.containers.gatk

    input:
    path cohort_vcf
    path cohort_tbi
    path ref
    path ref_index
    path ref_dict

    output:
    path "cohort.filtered.vcf.gz", emit: vcf
    path "cohort.filtered.vcf.gz.tbi", emit: tbi
    path "variants.tsv", emit: table

    script:
    """
    gatk VariantFiltration \\
        -R ${ref} \\
        -V ${cohort_vcf} \\
        -O cohort.filtered.vcf.gz \\
        --filter-expression "QD < 2.0" \\
        --filter-name "LowQD" \\
        2> variantfiltration.log

    test -s cohort.filtered.vcf.gz
    test -s cohort.filtered.vcf.gz.tbi

    printf 'chrom\\tpos\\tref\\talt\\tqual\\tfilter\\n' > variants.tsv

    bcftools query -f '%CHROM\\t%POS\\t%REF\\t%ALT\\t%QUAL\\t%FILTER\\n' \
        cohort.filtered.vcf.gz >> variants.tsv
    """
}
