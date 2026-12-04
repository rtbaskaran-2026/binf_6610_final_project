// Stage 2 - fastp - trimming
process FASTP {
    tag "${meta.id}"
    container params.containers.fastp

    input:
    tuple val(meta), path(reads)

    output:
    tuple val(meta), path('*.trim.fastq.gz'), emit: reads
    path "${meta.id}.fastp.json", emit: json

    script:
    def r1 = reads[0]
    def r2 = meta.single_end ? '' : "-I ${reads[1]} -O ${meta.id}_R2.trim.fastq.gz"

    """
    fastp \
        -i ${r1} \
        -o ${meta.id}_R1.trim.fastq.gz \
        ${r2} \
        -j ${meta.id}.fastp.json \
        -h ${meta.id}.fastp.html \
        2> ${meta.id}.fastp.log

    test -s ${meta.id}_R1.trim.fastq.gz

    if [[ "${meta.single_end}" == "false" ]]; then
        test -s ${meta.id}_R2.trim.fastq.gz
    fi

    lines=\$(gzip -dc ${meta.id}_R1.trim.fastq.gz | wc -l)
    if (( lines == 0 )); then
        echo "ERROR: ${meta.id}: no reads survived trimming" >&2
        exit 1
    fi
    """
}
