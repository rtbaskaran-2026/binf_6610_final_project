nextflow.enable.dsl = 2

include { VALIDATE } from './modules/validate'
include { FASTQC } from './modules/fastqc'
include { FASTP } from './modules/fastp'
include { BWA_MEM } from './modules/bwa_mem'
include { MARKDUPLICATES } from './modules/markduplicates'
include { HAPLOTYPECALLER } from './modules/haplotypecaller'
include { JOINT_GENOTYPE } from './modules/joint_genotype'
include { FILTER } from './modules/filter'
include { MULTIQC } from './modules/multiqc'
include { PUBLISH } from './modules/publish'

workflow {
    main:
    sheet = file(params.samplesheet)

    ch_samples = channel.fromPath(sheet)
        .splitCsv(header: true)
        .map { row ->
            def meta = [
                id: row.sample_id,
                single_end: row.library_type == 'single'
            ]

            def r1 = row.r1_fastq.startsWith('s3://')
                ? file(row.r1_fastq)
                : sheet.parent.resolve(row.r1_fastq)

            def reads = meta.single_end
                ? [r1]
                : [r1, row.r2_fastq.startsWith('s3://')
                    ? file(row.r2_fastq)
                    : sheet.parent.resolve(row.r2_fastq)]

            [meta, reads]
        }

    ref       = file(params.ref)
    ref_index = files("${params.ref}.*")
    ref_dict  = ref.resolveSibling("${ref.baseName}.dict")

    VALIDATE(
        sheet,
        ch_samples.map { _meta, reads -> reads }.collect(),
        ref,
        ref_index,
        ref_dict
    )

    ch_checked = ch_samples
        .combine(VALIDATE.out.sheet)
        .map { meta, reads, _validated -> [meta, reads] }

    FASTQC(ch_checked)
    FASTP(ch_checked)

    BWA_MEM(FASTP.out.reads, ref, ref_index)

    MARKDUPLICATES(BWA_MEM.out.sam)

    HAPLOTYPECALLER(
        MARKDUPLICATES.out.bam,
        ref,
        ref_index,
        ref_dict,
        params.region
    )

    ch_gvcfs = HAPLOTYPECALLER.out.gvcf
        .map { meta, gvcf, tbi -> gvcf }
        .collect()

    ch_tbis = HAPLOTYPECALLER.out.gvcf
        .map { meta, gvcf, tbi -> tbi }
        .collect()

    JOINT_GENOTYPE(
        ch_gvcfs,
        ch_tbis,
        ref,
        ref_index,
        ref_dict,
        params.region
    )

    FILTER(
        JOINT_GENOTYPE.out.vcf,
        JOINT_GENOTYPE.out.tbi,
        ref,
        ref_index,
        ref_dict
    )

    ch_qc_files = FASTQC.out.zip
        .mix(FASTP.out.json)
        .collect()

    MULTIQC(ch_qc_files)

    ch_final_results = FILTER.out.vcf
        .mix(
            FILTER.out.tbi,
            FILTER.out.table,
            MULTIQC.out.report
        )
        .collect()

    PUBLISH(VALIDATE.out.sheet, ch_final_results)

    publish:
    vcf       = FILTER.out.vcf
    vcf_index = FILTER.out.tbi
    variants  = FILTER.out.table
    multiqc   = MULTIQC.out.report
    manifest  = PUBLISH.out.manifest
    samples   = PUBLISH.out.samples
}

output {
    vcf {
        path '.'
    }
    vcf_index {
        path '.'
    }
    variants {
        path '.'
    }
    multiqc {
        path '.'
    }
    manifest {
        path '.'
    }
    samples {
        path '.'
    }
}
