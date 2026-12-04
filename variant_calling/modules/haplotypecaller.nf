process HAPLOTYPECALLER {
    tag "${meta.id}"
    container params.containers.gatk

    input:
    tuple val(meta), path(bam), path(bai)
    path ref
    path ref_index
    path ref_dict
    val region

    output:
    tuple val(meta), path("${meta.id}.g.vcf.gz"), path("${meta.id}.g.vcf.gz.tbi"), emit: gvcf

    script:
    """
    gatk HaplotypeCaller \
        -R ${ref} \
        -I ${bam} \
        -O ${meta.id}.g.vcf.gz \
        -L ${region} \
        -ERC GVCF \
        2> ${meta.id}_haplotypecaller.log

    test -s ${meta.id}.g.vcf.gz
    test -s ${meta.id}.g.vcf.gz.tbi
    """
}
