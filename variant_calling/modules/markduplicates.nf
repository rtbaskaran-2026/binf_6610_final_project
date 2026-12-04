process MARKDUPLICATES {
    tag "${meta.id}"
    container params.containers.gatk

    input:
    tuple val(meta), path(sam)

    output:
    tuple val(meta), path("${meta.id}.dedup.bam"), path("${meta.id}.dedup.bam.bai"), emit: bam
    path "${meta.id}_dup_metrics.txt", emit: metrics
    path "${meta.id}_flagstat.txt", emit: flagstat

    script:
    """
    samtools sort \
        -@ ${task.cpus} \
        -T sort_${meta.id} \
        -o ${meta.id}.sorted.bam \
        ${sam} \
        2> ${meta.id}_sort.log

    test -s ${meta.id}.sorted.bam

    gatk MarkDuplicates \
        -I ${meta.id}.sorted.bam \
        -O ${meta.id}.dedup.bam \
        -M ${meta.id}_dup_metrics.txt \
        2> ${meta.id}_markduplicates.log

    test -s ${meta.id}.dedup.bam
    test -s ${meta.id}_dup_metrics.txt

    samtools index ${meta.id}.dedup.bam \
        2> ${meta.id}_index.log

    test -s ${meta.id}.dedup.bam.bai

    samtools flagstat ${meta.id}.dedup.bam \
        > ${meta.id}_flagstat.txt

    test -s ${meta.id}_flagstat.txt
    """
}
