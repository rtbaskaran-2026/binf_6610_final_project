// Stage 3 - BWA-MEM alignment
process BWA_MEM {
    tag "${meta.id}"
    container params.containers.bwa

    input:
    tuple val(meta), path(reads)
    path ref
    path ref_index

    output:
    tuple val(meta), path("${meta.id}.sam"), emit: sam

    script:
    """
    bwa mem \
        -t ${task.cpus} \
        -R '@RG\\tID:${meta.id}\\tSM:${meta.id}' \
        ${ref} \
        ${reads.join(' ')} \
        > ${meta.id}.sam \
        2> ${meta.id}.bwa.log

    test -s ${meta.id}.sam

    records=\$(samtools view -c ${meta.id}.sam)

    if (( records == 0 )); then
        echo "ERROR: ${meta.id}: BWA-MEM produced no alignment records" >&2
        exit 1
    fi
    """
}
