// Stage 1 - qc of raw FASTQ reads
process FASTQC {
    tag "${meta.id}"
    container params.containers.fastqc

    input:
    tuple val(meta), path(reads)

    output:
    path '*_fastqc.zip', emit: zip

    script:
    """
    fastqc --threads ${task.cpus} --outdir . ${reads.join(' ')}
    """
}
