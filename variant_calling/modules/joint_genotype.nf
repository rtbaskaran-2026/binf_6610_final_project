process JOINT_GENOTYPE {
    container params.containers.gatk

    input:
    path gvcfs
    path tbis
    path ref
    path ref_index
    path ref_dict
    val region

    output:
    path "cohort.vcf.gz", emit: vcf
    path "cohort.vcf.gz.tbi", emit: tbi

    script:
    """
    : > sample_map.txt

    for gvcf in *.g.vcf.gz; do
        sample=\${gvcf%.g.vcf.gz}
        printf '%s\\t%s\\n' "\$sample" "\$gvcf" >> sample_map.txt
    done

    test -s sample_map.txt

    gatk GenomicsDBImport \
        --sample-name-map sample_map.txt \
        --genomicsdb-workspace-path genomicsdb \
        -L ${region} \
        --genomicsdb-shared-posixfs-optimizations true \
        2> genomicsdbimport.log

    test -d genomicsdb

    gatk GenotypeGVCFs \
        -R ${ref} \
        -V gendb://genomicsdb \
        -O cohort.vcf.gz \
        -L ${region} \
        2> genotypegvcfs.log

    test -s cohort.vcf.gz
    test -s cohort.vcf.gz.tbi
    """
}
