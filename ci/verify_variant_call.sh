#!/usr/bin/env bash
# verify_variant_call.sh: the variant-call image has its tools at the pinned versions
# (variant_calling/aws/Dockerfile) and the files its Batch job runs.
set -uo pipefail
fail=0
check() {  # check <name> <expected version> <command...>
  local name="$1" want="$2"; shift 2
  local got; got="$("$@" 2>&1 | head -20)"
  if grep -q -- "$want" <<<"$got"; then printf 'OK    %-10s %s\n' "$name" "$want"
  else printf 'FAIL  %-10s expected %s, got: %s\n' "$name" "$want" "$(head -1 <<<"$got")"; fail=1; fi
}
check bwa       0.7.19    bwa
check samtools  1.24      samtools --version
check bcftools  1.24      bcftools --version
check gatk      4.6.2.0   gatk --version
check fastqc    0.12.1    fastqc --version
check fastp     1.3.7     fastp --version
check multiqc   1.35      multiqc --version
check nextflow  25.10.0   nextflow -version
check snakemake 9.27.0    snakemake --version
check awscli    aws-cli/2 aws --version
for f in /usr/local/bin/batch_run.sh /pipeline/run_pipeline.sh /pipeline/main.nf /pipeline/Snakefile; do
  if [ -s "$f" ]; then printf 'OK    file       %s\n' "$f"; else printf 'FAIL  file       %s missing\n' "$f"; fail=1; fi
done
exit "$fail"
