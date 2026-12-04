import csv
import os
import re

# Check for unsupported configuration keys
KNOWN = {"samplesheet", "ref", "region", "outdir",
         "platform", "executor", "containers"}

unknown = sorted(set(config) - KNOWN)
if unknown:
    raise ValueError(f"unknown config key(s): {', '.join(unknown)}")

PIPELINE = {"name": "variant-call", "version": "1.0.0"}

OUT = config["outdir"]
BIN = os.path.join(workflow.basedir, "bin")

IMAGES = {
    name: f"docker://{image}"
    for name, image in config["containers"].items()
}

REF = config["ref"]
REF_FAI = REF + ".fai"
REF_BWA = [REF + ext for ext in (".amb", ".ann", ".bwt", ".pac", ".sa")]
REF_DICT = os.path.splitext(REF)[0] + ".dict"

SHEET = config["samplesheet"]

with open(SHEET) as fh:
    ROWS = list(csv.DictReader(fh))

SAMPLES = [row["sample_id"] for row in ROWS]
PAIRED = [row["sample_id"] for row in ROWS if row["library_type"] == "paired"]
SINGLE = [row["sample_id"] for row in ROWS if row["library_type"] == "single"]

def resolve(path):
    return path if os.path.isabs(path) else os.path.join(os.path.dirname(SHEET), path)

READS = {
    row["sample_id"]: [resolve(row["r1_fastq"])]
    + ([resolve(row["r2_fastq"])] if row["library_type"] == "paired" else [])
    for row in ROWS
}

def one_of(names):
    return "|".join(map(re.escape, names)) if names else "(?!)"


rule all:
    input:
        f"{OUT}/cohort.filtered.vcf.gz",
        f"{OUT}/variants.tsv",
        f"{OUT}/multiqc_report.html",
        f"{OUT}/samples.tsv",
        f"{OUT}/manifest.json",

# Stage 0: Validate the samplesheet and input files
rule validate:
    input:
        sheet=SHEET,
        reads=[read for sample in SAMPLES for read in READS[sample]],
        ref=REF,
        fai=REF_FAI,
        bwa=REF_BWA,
        dict=REF_DICT
    output:
        "work/validate/samplesheet.csv"
    log:
        "logs/validate.log"
    container:
        IMAGES["tools"]
    shell:
        """
        (bash {BIN}/validate_samplesheet.sh {input.sheet} {input.ref} &&
         cp {input.sheet} {output}) 2> {log}
        """

# Stage 1: Raw read quality control
rule fastqc:
    input:
        checked=rules.validate.output,
        reads=lambda wc: READS[wc.sample]
    output:
        zip="work/fastqc/{sample}.done"
    log:
        "logs/fastqc/{sample}.log"
    threads: 2
    container:
        IMAGES["fastqc"]
    shell:
        """
        mkdir -p work/fastqc
        fastqc --threads {threads} --outdir work/fastqc {input.reads} > {log} 2>&1
        touch {output.zip}
        """

# Stage 2a: Trim paired-end reads
rule fastp_paired:
    input:
        checked=rules.validate.output,
        r1=lambda wc: READS[wc.sample][0],
        r2=lambda wc: READS[wc.sample][1]
    output:
        r1="work/trim/{sample}_R1.trim.fastq.gz",
        r2="work/trim/{sample}_R2.trim.fastq.gz",
        json="work/trim/{sample}.fastp.json",
        html="work/trim/{sample}.fastp.html"
    log:
        "logs/fastp/{sample}.log"
    wildcard_constraints:
        sample=one_of(PAIRED)
    threads: 2
    container:
        IMAGES["fastp"]
    shell:
        """
        fastp \
            -i {input.r1} \
            -I {input.r2} \
            -o {output.r1} \
            -O {output.r2} \
            -j {output.json} \
            -h {output.html} \
            -w {threads} \
            2> {log}

        test -s {output.r1}
        test -s {output.r2}
        test "$(gzip -dc {output.r1} | wc -l)" -gt 0
        """

# Stage 2b: Trim single-end reads
rule fastp_single:
    input:
        checked=rules.validate.output,
        r1=lambda wc: READS[wc.sample][0]
    output:
        r1="work/trim/{sample}_R1.trim.fastq.gz",
        json="work/trim/{sample}.fastp.json",
        html="work/trim/{sample}.fastp.html"
    log:
        "logs/fastp/{sample}.log"
    wildcard_constraints:
        sample=one_of(SINGLE)
    threads: 2
    container:
        IMAGES["fastp"]
    shell:
        """
        fastp \
            -i {input.r1} \
            -o {output.r1} \
            -j {output.json} \
            -h {output.html} \
            -w {threads} \
            2> {log}

        test -s {output.r1}
        test "$(gzip -dc {output.r1} | wc -l)" -gt 0
        """


# Stage 3a: BWA-MEM alignment for paired-end reads
rule bwa_mem_paired:
    input:
        r1="work/trim/{sample}_R1.trim.fastq.gz",
        r2="work/trim/{sample}_R2.trim.fastq.gz",
        ref=REF,
        index=REF_BWA
    output:
        sam="work/align/{sample}.sam"
    log:
        "logs/bwa/{sample}.log"
    wildcard_constraints:
        sample=one_of(PAIRED)
    threads: 2
    container:
        IMAGES["bwa"]
    params:
        rg=lambda wc: f"@RG\\tID:{wc.sample}\\tSM:{wc.sample}"
    shell:
        """
        bwa mem -t {threads} \
            -R '{params.rg}' \
            {input.ref} \
            {input.r1} {input.r2} \
            > {output.sam} 2> {log}

        test -s {output.sam}
        test "$(samtools view -c -F 4 {output.sam})" -gt 0
        """


# Stage 3b: BWA-MEM alignment for single-end reads
rule bwa_mem_single:
    input:
        r1="work/trim/{sample}_R1.trim.fastq.gz",
        ref=REF,
        index=REF_BWA
    output:
        sam="work/align/{sample}.sam"
    log:
        "logs/bwa/{sample}.log"
    wildcard_constraints:
        sample=one_of(SINGLE)
    threads: 2
    container:
        IMAGES["bwa"]
    params:
        rg=lambda wc: f"@RG\\tID:{wc.sample}\\tSM:{wc.sample}"
    shell:
        """
        bwa mem -t {threads} \
            -R '{params.rg}' \
            {input.ref} \
            {input.r1} \
            > {output.sam} 2> {log}

        test -s {output.sam}
        test "$(samtools view -c -F 4 {output.sam})" -gt 0
        """


# Stage 4: Sort SAM, mark duplicates, index BAM, and collect metrics
rule markduplicates:
    input:
        sam="work/align/{sample}.sam"
    output:
        bam="work/bam/{sample}.dedup.bam",
        bai="work/bam/{sample}.dedup.bam.bai",
        metrics="work/bam/{sample}_dup_metrics.txt",
        flagstat="work/bam/{sample}_flagstat.txt"
    log:
        "logs/markduplicates/{sample}.log"
    threads: 2
    container:
        IMAGES["gatk"]
    shell:
        """
        samtools sort \
            -@ {threads} \
            -T work/bam/sort_{wildcards.sample} \
            -o work/bam/{wildcards.sample}.sorted.bam \
            {input.sam} 2> {log}

        test -s work/bam/{wildcards.sample}.sorted.bam

        gatk MarkDuplicates \
            -I work/bam/{wildcards.sample}.sorted.bam \
            -O {output.bam} \
            -M {output.metrics} \
            2>> {log}

        test -s {output.bam}
        test -s {output.metrics}

        samtools index {output.bam} 2>> {log}
        test -s {output.bai}

        samtools flagstat {output.bam} > {output.flagstat}
        test -s {output.flagstat}
        """


# Stage 5: Per-sample GVCF generation using GATK HaplotypeCaller
rule haplotypecaller:
    input:
        bam="work/bam/{sample}.dedup.bam",
        bai="work/bam/{sample}.dedup.bam.bai",
        ref=REF,
        fai=REF_FAI,
        dict=REF_DICT
    output:
        gvcf="work/gvcf/{sample}.g.vcf.gz",
        index="work/gvcf/{sample}.g.vcf.gz.tbi"
    log:
        "logs/haplotypecaller/{sample}.log"
    threads: 2
    container:
        IMAGES["gatk"]
    params:
        region=config["region"]
    shell:
        """
        gatk HaplotypeCaller \
            -R {input.ref} \
            -I {input.bam} \
            -O {output.gvcf} \
            -L {params.region} \
            -ERC GVCF \
            --native-pair-hmm-threads {threads} \
            2> {log}

        test -s {output.gvcf}
        test -s {output.index}
        """

# Stage 6: Import per-sample GVCFs and perform joint genotyping
rule joint_genotype:
    input:
        gvcfs=expand("work/gvcf/{sample}.g.vcf.gz", sample=SAMPLES),
        tbis=expand("work/gvcf/{sample}.g.vcf.gz.tbi", sample=SAMPLES),
        ref=REF,
        fai=REF_FAI,
        dict=REF_DICT
    output:
        vcf="work/joint/cohort.vcf.gz",
        index="work/joint/cohort.vcf.gz.tbi"
    log:
        "logs/joint_genotype.log"
    threads: 2
    container:
        IMAGES["gatk"]
    params:
        region=config["region"],
        workspace="work/joint/genomicsdb"
    shell:
        """
        # Build a sample-name map using absolute GVCF paths
        : > work/joint/sample_map.txt

        for gvcf in {input.gvcfs}; do
            sample=$(basename "$gvcf" .g.vcf.gz)
            printf '%s\\t%s\\n' \
                "$sample" "$(pwd)/$gvcf" \
                >> work/joint/sample_map.txt
        done

        test -s work/joint/sample_map.txt

        # Remove an incomplete workspace from a previous failed run
        rm -rf {params.workspace}

        gatk GenomicsDBImport \
            --sample-name-map work/joint/sample_map.txt \
            --genomicsdb-workspace-path {params.workspace} \
            -L {params.region} \
            --genomicsdb-shared-posixfs-optimizations true \
            2> {log}

        test -d {params.workspace}

        gatk GenotypeGVCFs \
            -R {input.ref} \
            -V gendb://{params.workspace} \
            -O {output.vcf} \
            -L {params.region} \
            2>> {log}

        test -s {output.vcf}
        test -s {output.index}
        """

# Stage 7: Hard-filter joint-called variants and export variant table
rule filter_variants:
    input:
        vcf="work/joint/cohort.vcf.gz",
        index="work/joint/cohort.vcf.gz.tbi",
        ref=REF,
        fai=REF_FAI,
        dict=REF_DICT
    output:
        vcf=f"{OUT}/cohort.filtered.vcf.gz",
        index=f"{OUT}/cohort.filtered.vcf.gz.tbi",
        table=f"{OUT}/variants.tsv"
    log:
        "logs/filter_variants.log"
    threads: 2
    container:
        IMAGES["gatk"]
    shell:
        """
        gatk VariantFiltration \
            -R {input.ref} \
            -V {input.vcf} \
            -O {output.vcf} \
            --filter-expression "QD < 2.0" \
            --filter-name "LowQD" \
            2> {log}

        test -s {output.vcf}
        test -s {output.index}

        printf 'chrom\\tpos\\tref\\talt\\tqual\\tfilter\\n' > {output.table}

        bcftools query \
            -f '%CHROM\\t%POS\\t%REF\\t%ALT\\t%QUAL\\t%FILTER\\n' \
            {output.vcf} >> {output.table}

        test -s {output.table}
        """

# Stage 8: Aggregate quality-control reports using MultiQC
rule multiqc:
    input:
        fastqc=expand("work/fastqc/{sample}.done", sample=SAMPLES),
        fastp=expand("work/trim/{sample}.fastp.json", sample=SAMPLES),
        metrics=expand("work/bam/{sample}_dup_metrics.txt", sample=SAMPLES),
        flagstat=expand("work/bam/{sample}_flagstat.txt", sample=SAMPLES)
    output:
        report=f"{OUT}/multiqc_report.html"
    log:
        "logs/multiqc.log"
    threads: 1
    container:
        IMAGES["multiqc"]
    shell:
        """
        multiqc -q -f \
            -o {OUT} \
            work/fastqc work/trim work/bam \
            > {log} 2>&1

        test -s {output.report}
        """

# Stage 9: Publish results and generate provenance manifest

PUBLISH_SHEET = rules.validate.output

PUBLISH_RESULTS = [
    f"{OUT}/cohort.filtered.vcf.gz",
    f"{OUT}/cohort.filtered.vcf.gz.tbi",
    f"{OUT}/variants.tsv",
    f"{OUT}/multiqc_report.html",
]

include: "rules/publish.smk"
